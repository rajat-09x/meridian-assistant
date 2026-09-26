from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.customers.store import CustomerStore
from app.schemas import (
    Account,
    AccountCreate,
    Customer,
    CustomerCreate,
    Transaction,
    TransactionCreate,
)

router = APIRouter(prefix="/customers", tags=["customers"])

UNKNOWN_CUSTOMER = {404: {"description": "Unknown customer"}}


def get_customers(request: Request) -> CustomerStore:
    return request.app.state.customers


Customers = Annotated[CustomerStore, Depends(get_customers)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_customer(body: CustomerCreate, customers: Customers) -> Customer:
    return customers.create_customer(body.name)


@router.get("")
async def list_customers(customers: Customers) -> list[Customer]:
    return customers.list_customers()


@router.get("/{customer_id}", responses=UNKNOWN_CUSTOMER)
async def get_customer(customer_id: str, customers: Customers) -> Customer:
    customer = customers.get_customer(customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "customer not found")
    return customer


@router.post(
    "/{customer_id}/accounts", status_code=status.HTTP_201_CREATED, responses=UNKNOWN_CUSTOMER
)
async def open_account(customer_id: str, body: AccountCreate, customers: Customers) -> Account:
    account = customers.open_account(customer_id, body.type, body.opening_balance)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "customer not found")
    return account


@router.post(
    "/{customer_id}/transactions",
    status_code=status.HTTP_201_CREATED,
    responses={404: {"description": "No such account for this customer"}},
)
async def post_transaction(
    customer_id: str, body: TransactionCreate, customers: Customers
) -> Transaction:
    transaction = customers.post_transaction(customer_id, body)
    if transaction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "account not found for this customer")
    return transaction


@router.get("/{customer_id}/transactions", responses=UNKNOWN_CUSTOMER)
async def list_transactions(
    customer_id: str,
    customers: Customers,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Transaction]:
    if customers.get_customer(customer_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "customer not found")
    return customers.transactions(customer_id, limit)
