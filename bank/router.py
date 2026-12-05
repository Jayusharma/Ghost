from fastapi import APIRouter , HTTPException , Header

from bank import service 
from bank import schema

from uuid import UUID

router = APIRouter()



@router.post("/customers", response_model=schema.CustomerOut, status_code=201, tags=["customers"])
def create_customer(body: schema.CustomerIn):
    return service.create_customer(body.name)


@router.get("/customers", response_model=list[schema.CustomerOut], tags=["customers"])
def list_customers():
    return service.list_customers()


@router.get("/customers/{customer_id}", response_model=schema.CustomerOut, tags=["customers"])
def get_customer(customer_id: UUID):
    customer = service.get_customer(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return customer


@router.post("/accounts", response_model=schema.AccountOut, status_code=201, tags=["accounts"])
def create_account(body: schema.AccountIn):
    account = service.create_account(body.customer_id)
    if account is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return account


@router.get("/customer/{account_id}/balance" , response_model= schema.AccountDetailOut ,  tags= ["customer_details"])
def get_account_detail(account_id: UUID):
    result = service.get_account_detail(account_id)
    if result is None:
        raise HTTPException(status_code=404 , detail="account not found ")
    return result


@router.post("/transfers" , response_model=schema.TransferOut , status_code=201 , tags=["transfers"])
def create_transfer(
    body:schema.TransferIn,
    idempotency_key: str = Header(min_length=8  , max_length=100)
):
    try:
        return service.create_transfer(
            idempotency_key, body.from_account_id , body.to_account_id , body.amount
        )
    except service.AccountNotFound:
        raise HTTPException(status_code=404 , detail="account not found")
    except service.InsufficientFunds:
        raise HTTPException(status_code=422 , detail="Insufficient balance ")
    except service.IdempotencyMismatch:
        raise HTTPException(status_code=409 , detail="idemptoency key didn't match for already settled transfer ")