import anthropic
from sqlalchemy import func
import os
from dotenv import load_dotenv
from datetime import date, datetime, timedelta

# HOW THIS FILE WORKS
# 1. get_org_data: pulls this org's live inventory and puts it in the prompt.
# 2. TOOLS: add_stock, remove_stock, create_item, set_expiration (what Claude can ask for).
# 3. run_tool: MY code finds the item in this org only, checks the amount,
#    blocks negative stock, and saves the change as PENDING (not applied yet).
# 4. chat_with_claude: sends message + inventory to Claude. If Claude asks for a tool,
#    run it and ask the user "Are you sure?" Only a "yes" applies the change; "no" cancels.
# 5. generate_weekly_report: collects the past week (stock, donations, distributions),
#    Claude writes a plain-text summary, saved to weekly_reports.
# Every Q&A is saved to chat_messages. Claude never writes to the database directly.
load_dotenv()
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

import models
def get_org_data(db,org_id):
    inventories=db.query(models.Inventory).filter( 
        #grabs only this org's inventory rows from MySQL
        models.Inventory.org_id==org_id).all()
    lines=[] #empty list that'll collect one text line per item
    for inventory in inventories:
        exp = f", expires {inventory.expiration_date}" if inventory.expiration_date else ""
        lines.append(f"- {inventory.name}: {inventory.quantity} {inventory.unit} (low below {inventory.low_threshold}{exp})")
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
    {
        "name": "create_item",
        "description": "Create a NEW inventory item that is not in the inventory list yet.",
        "input_schema": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string"},
                "amount": {"type": "integer", "description": "Starting quantity, 0 or more"},
                "unit": {"type": "string", "description": "e.g. cases, kg, units, bottles, cans"},
                "category": {"type": "string", "description": "e.g. Dairy, Bakery, Beverages, Dry goods, Produce, Protein, Supplies"},
                "low_threshold": {"type": "integer", "description": "Low-stock alert level, default 5"},
                "expiration_date": {"type": "string", "description": "YYYY-MM-DD, only if the user gave one"},
            },
            "required": ["item_name", "amount", "unit"],
        },
    },
    {
        "name": "set_expiration",
        "description": "Set or change the expiration date of an existing inventory item.",
        "input_schema": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string", "description": "Exact item name from the inventory list"},
                "expiration_date": {"type": "string", "description": "YYYY-MM-DD"},
            },
            "required": ["item_name", "expiration_date"],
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
        func.lower(models.Inventory.name) == item_name.lower(),
    ).first()


def parse_date(value):
    # accept only a real YYYY-MM-DD date; returns (date, error)
    if not value:
        return None, None
    try:
        d = date.fromisoformat(str(value).strip())
    except ValueError:
        return None, "Error: the date must look like 2027-01-05."
    if d.year < 2000 or d.year > 2100:
        return None, "Error: that date doesn't look right."
    return d, None


def propose_new_item(db, org_id, item_name, args):
    # validate a new item; store it as pending until the user says yes
    if not item_name or len(item_name) > 100:
        return "Error: the item needs a name of 1 to 100 characters."
    if find_item(db, org_id, item_name):
        return f"Error: {item_name} already exists. Use add_stock instead."
    try:
        amount = int(args.get("amount", 0))
        low = int(args.get("low_threshold") or 5)
    except (TypeError, ValueError):
        return "Error: amount and low_threshold must be whole numbers."
    if amount < 0 or amount > 10000 or low < 0 or low > 10000:
        return "Error: amounts must be between 0 and 10000."
    unit = str(args.get("unit") or "units").strip()[:20]
    category = str(args.get("category") or "General").strip()[:50]
    exp, err = parse_date(args.get("expiration_date"))
    if err:
        return err
    PENDING[org_id] = {"new_item": {"name": item_name, "quantity": amount, "unit": unit,
                                    "category": category, "low_threshold": low,
                                    "expiration_date": exp},
                       "expires": datetime.now() + timedelta(minutes=PENDING_MINUTES)}
    exp_text = f"expires {exp:%b %-d, %Y}" if exp else "no expiration set"
    return (f"Pending, not saved yet: create new item {item_name}, {amount} {unit}, "
            f"category {category}, low-stock alert at {low}, {exp_text}. "
            f"Ask the user to confirm by replying yes or no.")


def run_tool(db, org_id, name, args):
    # Validate what Claude proposed. Nothing is saved here:
    # the change is stored as pending until the user says yes.
    item_name = str(args.get("item_name", "")).strip()
    if name == "create_item":
        return propose_new_item(db, org_id, item_name, args)
    item = find_item(db, org_id, item_name)
    if not item:
        names = [i.name for i in db.query(models.Inventory).filter(models.Inventory.org_id == org_id).all()]
        return f"Error: no item called '{item_name}'. Items are: {', '.join(names)}"

    if name == "set_expiration":
        exp, err = parse_date(args.get("expiration_date"))
        if err or not exp:
            return err or "Error: a date is needed."
        old = f"{item.expiration_date:%b %-d, %Y}" if item.expiration_date else "no date"
        PENDING[org_id] = {"item_id": item.id, "expiration": exp,
                           "expires": datetime.now() + timedelta(minutes=PENDING_MINUTES)}
        return (f"Pending, not saved yet: {item.name} expiration would change from {old} "
                f"to {exp:%b %-d, %Y}. Ask the user to confirm by replying yes or no.")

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
    if "new_item" in pending:
        new = pending["new_item"]
        if answer in NO:
            return f"Okay, nothing was changed. {new['name']} was not added."
        if find_item(db, org_id, new["name"]):
            return f"{new['name']} already exists now, so nothing was added."
        db.add(models.Inventory(org_id=org_id, **new))
        db.commit()
        exp_text = f", expires {new['expiration_date']:%b %-d, %Y}" if new["expiration_date"] else ""
        return (f"Done. Added {new['name']}: {new['quantity']} {new['unit']} "
                f"({new['category']}, low-stock alert at {new['low_threshold']}{exp_text}).")
    item = db.query(models.Inventory).filter(
        models.Inventory.id == pending["item_id"],
        models.Inventory.org_id == org_id,
    ).first()
    if not item:
        return "That item no longer exists, so nothing was changed."
    if "expiration" in pending:
        if answer in NO:
            return f"Okay, nothing was changed for {item.name}."
        item.expiration_date = pending["expiration"]
        db.commit()
        return f"Done. {item.name} now expires {item.expiration_date:%b %-d, %Y}."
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
    system_prompt = f"""You are assistant for {org.name}, a {org.type}. Today is {date.today():%A, %B %-d, %Y}.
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
    If the user wants to add an item that is NOT in the inventory list, call create_item
    right away. Pick a sensible unit and category from what they said, and a low-stock
    alert of 5 unless they give one. Pass expiration_date as YYYY-MM-DD only if they gave one.
    To set or change an expiration date on an existing item, call set_expiration right away.
    After the tool result says Pending, reply in one short sentence: Are you sure?
    show the old and new amount (or the new item's details), and tell them to reply yes or no."""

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
