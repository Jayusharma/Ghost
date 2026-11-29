from fastapi import APIRouter , HTTPException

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


@router.get("customer/{account_id}/balance" , response_model= schema.customer_detail , status_code=201 , tags= ["customer_details"])
def get_amount(account_id: UUID):
    result = service.get_amount(account_id)
    if result is None:
        raise HTTPException(status_code=404 , detail="account not found ")
    return result