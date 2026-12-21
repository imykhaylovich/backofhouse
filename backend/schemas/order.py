from pydantic import BaseModel
from datetime import datetime
from typing import Optional
class OrderBase(BaseModel):
    type:str
    status: Optional[str]=None
    notes: Optional[str]=None

class OrderCreate(OrderBase):
    pass

class OrderResponse(OrderBase):
    id:int
    org_id:int
    created_at:datetime
    
    class Config:
        from_attributes=True
# Order schemas: create takes direction (incoming/outgoing) and notes, status starts pending;
# update changes status (confirmed/fulfilled); response adds id, org_id, status and date. No item or quantity, so no stock change.
