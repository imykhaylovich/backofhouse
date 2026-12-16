import anthropic
import os
from dotenv import load_dotenv
from datetime import date, datetime, timedelta

load_dotenv()
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

import models
def get_org_data(db,org_id):
    inventories=db.query(models.Inventory).filter( 
        #grabs only this org's inventory rows from MySQL
        models.Inventory.org_id==org_id).all()
    lines=[] #empty list that'll collect one text line per item
    for inventory in inventories:
        lines.append(f"- {inventory.name}: {inventory.quantity} {inventory.unit} (low below {inventory.low_threshold})")
    if not lines:
        return "No inventory items yet."
    return "\n".join(lines)
        # glues all lines into one text block; sits 
        #outside the loop so it runs once after every item is processed

# Tools Claude may ask to use. Claude only PROPOSES a change;
# run_tool() below validates and applies it, scoped to this org.
TOOLS = [
    {
        "name": "add_stock",
        "description": "Add units to an existing inventory item, e.g. when a delivery arrives. Use only when the user clearly asks to add or restock.",
        "input_schema": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string", "description": "Exact item name from the inventory list"},
                "amount": {"type": "integer", "description": "How many units to add, 1 or more"},
            },
            "required": ["item_name", "amount"],
        },
    },
    {
        "name": "remove_stock",
        "description": "Remove units from an existing inventory item, e.g. when items are used, sold or thrown out. Use only when the user clearly asks to remove or use up stock.",
        "input_schema": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string", "description": "Exact item name from the inventory list"},
                "amount": {"type": "integer", "description": "How many units to remove, 1 or more"},
            },
            "required": ["item_name", "amount"],
        },
    },
]


# Pending changes waiting for a yes/no, one per org.
# Kept in memory: simple, and it resets if the server restarts.
PENDING = {}
PENDING_MINUTES = 10
YES = {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "confirm", "do it", "yes please"}
NO = {"no", "n", "nope", "cancel", "stop", "don't", "dont", "no thanks"}


def find_item(db, org_id, item_name):
    # look up an item by name, ONLY inside this org
    return db.query(models.Inventory).filter(
        models.Inventory.org_id == org_id,
        models.Inventory.name.ilike(item_name),
    ).first()


def run_tool(db, org_id, name, args):
    # Validate what Claude proposed. Nothing is saved here:
    # the change is stored as pending until the user says yes.
    item_name = str(args.get("item_name", "")).strip()
    item = find_item(db, org_id, item_name)
    if not item:
        names = [i.name for i in db.query(models.Inventory).filter(models.Inventory.org_id == org_id).all()]
        return f"Error: no item called '{item_name}'. Items are: {', '.join(names)}"

    try:
        amount = int(args.get("amount", 0))
    except (TypeError, ValueError):
        return "Error: amount must be a whole number."
    if amount < 1 or amount > 10000:
        return "Error: amount must be between 1 and 10000."

    if name == "add_stock":
        change = amount
    elif name == "remove_stock":
        change = -amount
    else:
        return f"Error: unknown tool {name}."

    new_qty = item.quantity + change
    if new_qty < 0:
        return f"Error: not enough stock. {item.name} has only {item.quantity} {item.unit}."

    PENDING[org_id] = {"item_id": item.id, "change": change,
                       "expires": datetime.now() + timedelta(minutes=PENDING_MINUTES)}
    return (f"Pending, not saved yet: {item.name} would go from {item.quantity} to {new_qty} {item.unit}. "
            f"Ask the user to confirm by replying yes or no.")


def handle_confirmation(db, org_id, user_message):
    # If a change is waiting and the user answered yes or no, handle it here
    # in code, without asking the AI. Returns the reply, or None to continue normally.
    pending = PENDING.get(org_id)
    if not pending:
        return None
    answer = user_message.strip().lower().strip(".!")
    if pending["expires"] < datetime.now():
        PENDING.pop(org_id, None)
        return None
    if answer not in YES and answer not in NO:
        PENDING.pop(org_id, None)  # user moved on, drop the pending change
        return None

    PENDING.pop(org_id, None)
    item = db.query(models.Inventory).filter(
        models.Inventory.id == pending["item_id"],
        models.Inventory.org_id == org_id,
    ).first()
    if not item:
        return "That item no longer exists, so nothing was changed."
    if answer in NO:
        return f"Okay, nothing was changed. {item.name} is still {item.quantity} {item.unit}."

    # check again: stock may have changed since the question was asked
    if item.quantity + pending["change"] < 0:
        return f"Stock changed in the meantime. {item.name} has only {item.quantity} {item.unit}, so nothing was changed."
    item.quantity += pending["change"]
    db.commit()
    return f"Done. Here's your updated stock: {item.name} is now {item.quantity} {item.unit}."


def chat_with_claude(db, org, user_message):
    # 1. a yes/no to a pending change is handled by code, not the AI
    reply = handle_confirmation(db, org.id, user_message)
    if reply:
        return reply

    inventory_data = get_org_data(db, org.id)
    system_prompt = f"""You are assistant for {org.name}, a {org.type}.
    Their current inventory is {inventory_data}
    Answer questions clearly. The user is not technical.
    Reply in plain text only, no markdown symbols like ** or # or ---.
    Group items by status using 🔴 for low, 🟡 for watch, 🟢 for fine.
    One item per line, keep it short.
    When the user asks to add, restock, use or remove items, call the add_stock or
    remove_stock tool RIGHT AWAY in this same reply. Do not ask for confirmation before
    calling the tool. The system holds the change and asks the user to confirm for you.
    Use the exact item name from the inventory list. Only if the item or amount is truly
    unclear, ask a question instead. Propose one change at a time.
    After the tool result says Pending, reply in one short sentence: Are you sure?
    show the old and new amount, and tell them to reply yes or no."""

    messages = [{"role": "user", "content": user_message}]

    # Loop: Claude may ask for a tool, we run it, send back the result,
    # and Claude then writes the final answer. Capped at 5 rounds.
    for _ in range(5):
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1000,
            system=system_prompt,
            tools=TOOLS,
            messages=messages,
        )
        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if b.type == "text")

        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": run_tool(db, org.id, block.name, block.input),
                })
        messages.append({"role": "user", "content": results})

    return "Sorry, I couldn't finish that. Please try again."

    # chat_with_claude
#
# Lets a manager ask questions about their business in plain English and get
# answers grounded in their own live data. This is a lightweight RAG pattern:
# 1. Retrieve — pull this org's inventory from MySQL, scoped by org_id so one
#    org can never see another's data through the AI
# 2. Inject — build a system prompt containing that data plus instructions on
#    who Claude is and how to respond
# 3. Call — send the system prompt and the user's question to the Claude API
# 4. Extract — pull the text out of Claude's structured response
# No fine-tuning needed: data is fetched fresh at request time, so answers
# always reflect current inventory.

def generate_weekly_report(db,org):
    week_end=date.today()
    week_start=week_end-timedelta(days=7)
    inventory_data = get_org_data(db, org.id)

    donations = db.query(models.Donation).filter(
        models.Donation.org_id == org.id,
        models.Donation.donated_at >= week_start
    ).all()

    distributions = db.query(models.Distribution).filter(
        models.Distribution.org_id == org.id,
        models.Distribution.distributed_at >= week_start
    ).all()

    donation_units = sum(d.quantity for d in donations)
    households = sum(d.recipient_count or 0 for d in distributions)
    prompt = f"""Write a short weekly operations summary for {org.name}, a {org.type}.

Week of {week_start} to {week_end}.

Current inventory:
{inventory_data}

This week's activity:
- {len(donations)} donations logged, {donation_units} units received
- {len(distributions)} distributions, {households} households served

Keep it under 250 words, plain English, for a manager who is not technical.
Cover: overall status, what needs restocking, and 2-3 action items for next week.
Write in plain text with no markdown formatting, no # or * characters."""
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{"role": "user", "content": prompt}]
    )
    report_text = response.content[0].text
    report = models.WeeklyReport(
        org_id=org.id,
        week_start=week_start,
        week_end=week_end,
        report_text=report_text,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report
