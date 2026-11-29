from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CustomerIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)


class CustomerOut(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class AccountIn(BaseModel):
    customer_id: UUID


class AccountOut(BaseModel):
    id: UUID
    customer_id: UUID
    account_number: str
    opened_at: datetime

class customer_detail(BaseModel):
    id: UUID
    name: str 
    account_number: str
    amount: int | None = None