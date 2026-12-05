from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field , model_validator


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

class AccountDetailOut(BaseModel):
    account_id: UUID
    account_number: str
    name: str
    balance: int

class TransferOut(BaseModel):
    id: UUID
    idempotency_key: str 
    status : str
    from_account_id: UUID
    to_account_id: UUID 
    amount: int 
    created_at: datetime
    replayed: bool

class TransferIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    from_account_id: UUID 
    to_account_id: UUID 
    amount: int = Field(gt= 0 , le=10000000)

    @model_validator(mode="after")
    def accounts_differ(self):
        if self.from_account_id == self.to_account_id:
            raise ValueError('from and to add accounts must differ')
        return self