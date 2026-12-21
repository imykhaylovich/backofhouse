from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class DistributionBase(BaseModel):
    inventory_id: Optional[int] = None
    quantity: int
    recipient_count: Optional[int] = None
    notes: Optional[str] = None

class DistributionCreate(DistributionBase):
    pass

class DistributionResponse(DistributionBase):
    id: int
    org_id: int
    distributed_at: datetime

    class Config:
        from_attributes = True

# Distribution schemas: create needs inventory_id, quantity, recipient_count (notes optional);
# response adds id, org_id and distributed_at for the history list.