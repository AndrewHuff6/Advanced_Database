"""
Shop API with standardized responses.

Run:  uvicorn api:app --reload --port 8000
Docs: http://localhost:8000/docs
"""
import re
from datetime import datetime, timezone
from pathlib import Path

from bson.decimal128 import Decimal128
from fastapi import Depends, FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import DuplicateKeyError, PyMongoError
from starlette.exceptions import HTTPException as StarletteHTTPException

from db import get_database, next_id
from responses import (
    ApiError,
    api_error_handler,
    error,
    http_exception_handler,
    success,
    unexpected_error_handler,
    validation_error_handler,
)

app = FastAPI(title="Shop API (standardized responses)")


async def database_error_handler(request, exc: PyMongoError):
    # Never echo the driver's message: it can contain hosts or connection details.
    return error(503, "Database unavailable")


# One handler per kind of failure, all producing the same envelope.
app.add_exception_handler(ApiError, api_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(PyMongoError, database_error_handler)
app.add_exception_handler(Exception, unexpected_error_handler)


# ---- helpers (MongoDB specific; formatting lives in responses.py) -----------

def clean(doc):
    """Drop Mongo's _id and turn Decimal128 into a string for JSON."""
    if doc is None:
        return None
    out = {}
    for key, value in doc.items():
        if key == "_id":
            continue
        out[key] = str(value.to_decimal()) if isinstance(value, Decimal128) else value
    return out


def product_filter(q: str) -> dict:
    """Case-insensitive 'name contains q'. re.escape stops regex injection."""
    q = q.strip()
    return {"name": {"$regex": re.escape(q), "$options": "i"}} if q else {}


# ---- request bodies -----------------------------------------------------------

class CustomerIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: str) -> str:
        return v.lower()


class PurchaseIn(BaseModel):
    customer_id: int
    product_id: int
    quantity: int = Field(default=1, ge=1, le=1000)


# ---- products -----------------------------------------------------------------

@app.get("/api/products")
def list_products(
    q: str = "",
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db=Depends(get_database),
):
    flt = product_filter(q)
    total = db.products.count_documents(flt)  # same filter as the data query
    cursor = (
        db.products.find(flt)
        .sort([("name", 1), ("id", 1)])  # id breaks ties between equal names
        .skip(offset)                    # pagination happens inside the database
        .limit(limit)
    )
    return success([clean(d) for d in cursor], total_size=total, offset=offset, limit=limit)


@app.get("/api/products/{product_id}")
def get_product(product_id: int, db=Depends(get_database)):
    doc = db.products.find_one({"id": product_id})
    if doc is None:
        raise ApiError(404, f"Product {product_id} not found")
    return success(clean(doc))


# ---- customers ----------------------------------------------------------------

@app.get("/api/customers")
def list_customers(limit: int = Query(100, ge=1, le=100), db=Depends(get_database)):
    total = db.customers.count_documents({})
    docs = db.customers.find({}).sort("id", 1).limit(limit)
    return success([clean(d) for d in docs], total_size=total, limit=limit)


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: int, db=Depends(get_database)):
    doc = db.customers.find_one({"id": customer_id})
    if doc is None:
        raise ApiError(404, f"Customer {customer_id} not found")
    return success(clean(doc))


@app.get("/api/customers/{customer_id}/purchases")
def list_customer_purchases(customer_id: int, db=Depends(get_database)):
    if db.customers.find_one({"id": customer_id}) is None:
        raise ApiError(404, f"Customer {customer_id} not found")
    docs = db.purchases.find({"customer_id": customer_id}).sort("id", 1)
    return success([clean(d) for d in docs])


@app.post("/api/customers")
def create_customer(body: CustomerIn, db=Depends(get_database)):
    duplicate = ApiError(409, f"A customer with email {body.email} already exists")
    if db.customers.find_one({"email": body.email}) is not None:
        raise duplicate
    doc = {"id": next_id(db, "customers"), "name": body.name, "email": body.email}
    try:
        db.customers.insert_one(doc)  # unique index also guards a race
    except DuplicateKeyError:
        raise duplicate
    return success(clean(doc), status_code=201)


# ---- purchases ----------------------------------------------------------------

@app.post("/api/purchases")
def create_purchase(body: PurchaseIn, db=Depends(get_database)):
    if db.customers.find_one({"id": body.customer_id}) is None:
        raise ApiError(404, f"Customer {body.customer_id} not found")
    product = db.products.find_one({"id": body.product_id})
    if product is None:
        raise ApiError(404, f"Product {body.product_id} not found")
    doc = {
        "id": next_id(db, "purchases"),
        "customer_id": body.customer_id,
        "product_id": body.product_id,
        "quantity": body.quantity,
        "unit_price": product.get("price"),
        "purchased_at": datetime.now(timezone.utc),
    }
    db.purchases.insert_one(doc)
    return success(clean(doc), status_code=201)


# ---- browser page ---------------------------------------------------------------

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))
