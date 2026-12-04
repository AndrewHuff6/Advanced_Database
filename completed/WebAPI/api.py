"""
Store API: serves the page and the JSON routes (FastAPI + MongoDB + Redis cache).

Run:  uvicorn api:app --reload --port 8000     then open http://localhost:8000/

Data model assumed (adjust the field names here if your database differs):
  customers  {id, name, email, state, zip_code, cards: [{card_number}]}
  products   {id, name, price: Decimal128}
  purchases  {id, customer_id, product_id, card_id, card_last4, quantity,
              unit_price: Decimal128, total: Decimal128, purchased_at}
  counters   {_id: "<collection>", seq}
"""
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

import redis
from bson.decimal128 import Decimal128
from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "noidx_10k_dev")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "60"))
CENTS = Decimal("0.01")
VERSION_KEY = "products:version"

state = {}  # filled once at startup: one MongoDB client, one Redis client


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=3000)  # connect ONCE
    state["db"] = client[MONGO_DB]
    # short timeouts: a dead Redis must slow a search by milliseconds, not seconds
    state["cache"] = redis.Redis.from_url(
        REDIS_URL, socket_connect_timeout=0.3, socket_timeout=0.3
    )
    try:
        state["db"].customers.create_index("email", unique=True)
    except PyMongoError:
        pass  # existing duplicates: the route still checks in code
    yield
    client.close()


app = FastAPI(title="Store API", lifespan=lifespan)


def get_db():
    return state["db"]


def get_cache():
    return state["cache"]


# ---- money: Decimal128 in Mongo, Decimal in Python, string in JSON -----------

def to_decimal(value) -> Decimal:
    return value.to_decimal() if isinstance(value, Decimal128) else Decimal(str(value))


def money_str(value) -> Optional[str]:
    return None if value is None else str(to_decimal(value).quantize(CENTS, ROUND_HALF_UP))


def to_decimal128(value: Decimal) -> Decimal128:
    return Decimal128(value.quantize(CENTS, ROUND_HALF_UP))


def iso(dt: Optional[datetime]) -> Optional[str]:
    """Mongo returns naive UTC datetimes; mark them UTC so browsers convert correctly."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt.tzinfo is None else dt.isoformat()


def product_out(doc: dict) -> dict:
    return {"id": doc["id"], "name": doc["name"], "price": money_str(doc["price"])}


def last4(card: dict) -> str:
    return str(card.get("card_number", ""))[-4:]


def card_id(customer: dict, index: int, card: dict) -> str:
    """A card's id: its own id if the data has one, else '<customer id>-<position>'.
    Ids are unique across customers, so a purchase can name someone else's card (and get a 400)."""
    return str(card.get("card_id") or card.get("id") or f"{customer['id']}-{index}")


def next_id(db, name: str) -> int:
    """Atomic id from the counters collection (never 'highest id + 1')."""
    top = db[name].find_one({}, sort=[("id", -1)], projection={"id": 1, "_id": 0})
    db.counters.update_one(
        {"_id": name}, {"$setOnInsert": {"seq": top["id"] if top else 0}}, upsert=True
    )
    doc = db.counters.find_one_and_update(
        {"_id": name}, {"$inc": {"seq": 1}}, return_document=ReturnDocument.AFTER
    )
    return doc["seq"]


# ---- page ---------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def home():
    # One explicit file. Never mount the whole folder: that would publish api.py and .env.
    return FileResponse(Path(__file__).with_name("index.html"))


# ---- customers ----------------------------------------------------------------

@app.get("/api/customers")
def list_customers(db=Depends(get_db)):
    docs = db.customers.find({}, {"_id": 0, "id": 1, "name": 1}).sort([("name", 1), ("id", 1)])
    return list(docs)


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: int, db=Depends(get_db)):
    doc = db.customers.find_one({"id": customer_id})
    if doc is None:
        raise HTTPException(404, f"Customer {customer_id} was not found.")
    return {
        "id": doc["id"],
        "name": doc["name"],
        "email": doc.get("email"),
        "state": doc.get("state"),
        "cards": [{"id": card_id(doc, i, c), "last4": last4(c)}  # never the full number
                  for i, c in enumerate(doc.get("cards", []))],
    }


@app.get("/api/customers/{customer_id}/purchases")
def customer_purchases(customer_id: int, db=Depends(get_db)):
    if db.customers.find_one({"id": customer_id}, {"_id": 1}) is None:
        raise HTTPException(404, f"Customer {customer_id} was not found.")
    docs = list(
        db.purchases.find({"customer_id": customer_id})
        .sort([("purchased_at", -1), ("id", -1)])  # newest first; id breaks ties
        .limit(10)
    )
    ids = list({d["product_id"] for d in docs})
    names = {p["id"]: p["name"] for p in db.products.find({"id": {"$in": ids}}, {"id": 1, "name": 1})}
    return [
        {
            "id": d["id"],
            "product_id": d["product_id"],
            "product_name": names.get(d["product_id"], f"Product {d['product_id']}"),
            "quantity": d["quantity"],
            "total": money_str(d.get("total")),
            "purchased_at": iso(d.get("purchased_at")),
        }
        for d in docs
    ]


class CustomerIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    state: str = Field(pattern=r"^[A-Za-z]{2}$")
    zip_code: str = Field(pattern=r"^\d{5}(-\d{4})?$")
    card_number: Optional[str] = Field(default=None, pattern=r"^\d{12,19}$")

    @field_validator("card_number", mode="before")
    @classmethod
    def clean_card(cls, v):
        if isinstance(v, str):
            v = re.sub(r"[ -]", "", v)
        return v or None

    @field_validator("email")
    @classmethod
    def lower_email(cls, v):
        return v.lower()

    @field_validator("state")
    @classmethod
    def upper_state(cls, v):
        return v.upper()


@app.post("/api/customers", status_code=201)
def create_customer(body: CustomerIn, db=Depends(get_db)):
    duplicate = HTTPException(409, f"A customer with the email {body.email} already exists.")
    if db.customers.find_one({"email": body.email}, {"_id": 1}) is not None:
        raise duplicate
    doc = {
        "id": next_id(db, "customers"),
        "name": body.name,
        "email": body.email,
        "state": body.state,
        "zip_code": body.zip_code,
        "cards": [{"card_number": body.card_number}] if body.card_number else [],
    }
    try:
        db.customers.insert_one(doc)
    except DuplicateKeyError:
        raise duplicate
    return {"id": doc["id"], "name": doc["name"]}


# ---- products (cached search) ---------------------------------------------------

SORTS = {  # the browser sends a NAME; we choose the field. Every sort ends in a tie-breaker.
    "name": [("name", 1), ("id", 1)],
    "name_desc": [("name", -1), ("id", 1)],
    "price": [("price", 1), ("id", 1)],
    "price_desc": [("price", -1), ("id", 1)],
}


@app.get("/api/products")
def search_products(
    response: Response,
    q: Optional[str] = Query(None, max_length=100),
    min_price: Optional[Decimal] = Query(None, ge=0, le=1000000),
    max_price: Optional[Decimal] = Query(None, ge=0, le=1000000),
    sort: Literal["name", "name_desc", "price", "price_desc"] = "name",
    limit: int = Query(20, ge=1, le=100),
    whole: bool = False,
    db=Depends(get_db),
    cache=Depends(get_cache),
):
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(422, "The minimum price cannot be higher than the maximum price.")
    q = (q or "").strip()

    # cache key: a version number (bumped on price changes) + every parameter
    status, key, cached = "OFF", "none", None
    try:
        version = int(cache.get(VERSION_KEY) or 0)
        key = (f"products:v{version}:q={quote(q)}&whole={int(whole)}&min={min_price or ''}"
               f"&max={max_price or ''}&sort={sort}&limit={limit}")
        cached = cache.get(key)
        status = "HIT" if cached is not None else "MISS"
    except redis.RedisError:
        status = "OFF"  # Redis down: slower, never broken
    response.headers["X-Cache"] = status
    response.headers["X-Cache-Key"] = key
    if cached is not None:
        return json.loads(cached)

    flt = {}
    if q:
        pattern = re.escape(q)  # user text is data, not a regex
        if whole:
            pattern = rf"\b{pattern}\b"
        flt["name"] = {"$regex": pattern, "$options": "i"}
    price = {}
    if min_price is not None:
        price["$gte"] = Decimal128(min_price)
    if max_price is not None:
        price["$lte"] = Decimal128(max_price)
    if price:
        flt["price"] = price
    result = [product_out(d) for d in db.products.find(flt).sort(SORTS[sort]).limit(limit)]

    if status == "MISS":
        try:
            cache.setex(key, CACHE_SECONDS, json.dumps(result))
        except redis.RedisError:
            response.headers["X-Cache"] = "OFF"
    return result


@app.get("/api/products/{product_id}")
def get_product(product_id: int, db=Depends(get_db)):  # never cached: counts must be current
    doc = db.products.find_one({"id": product_id})
    if doc is None:
        raise HTTPException(404, f"Product {product_id} was not found.")
    out = product_out(doc)
    out["purchase_count"] = db.purchases.count_documents({"product_id": product_id})
    return out


class PriceIn(BaseModel):
    price: Decimal = Field(gt=0, le=1000000, decimal_places=2)


@app.patch("/api/products/{product_id}/price")
def change_price(product_id: int, body: PriceIn, db=Depends(get_db), cache=Depends(get_cache)):
    doc = db.products.find_one_and_update(
        {"id": product_id},
        {"$set": {"price": to_decimal128(body.price)}},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        raise HTTPException(404, f"Product {product_id} was not found.")
    try:
        cache.incr(VERSION_KEY)  # every cached search key contains the version: all go stale at once
    except redis.RedisError:
        pass
    return product_out(doc)


# ---- purchases -------------------------------------------------------------------

class PurchaseIn(BaseModel):
    customer_id: int
    product_id: int
    card_id: str = Field(min_length=1, max_length=40)
    quantity: int = Field(ge=1, le=10)  # ids and quantity only: the price is never accepted


@app.post("/api/purchases", status_code=201)
def create_purchase(body: PurchaseIn, db=Depends(get_db)):
    customer = db.customers.find_one({"id": body.customer_id})
    if customer is None:
        raise HTTPException(404, f"Customer {body.customer_id} was not found.")
    product = db.products.find_one({"id": body.product_id})
    if product is None:
        raise HTTPException(404, f"Product {body.product_id} was not found.")
    cards = {card_id(customer, i, c): c for i, c in enumerate(customer.get("cards", []))}
    if body.card_id not in cards:
        raise HTTPException(400, "That card does not belong to this customer.")
    card_last4 = last4(cards[body.card_id])

    unit_price = to_decimal(product["price"])          # the SERVER sets the price
    total = (unit_price * body.quantity).quantize(CENTS, ROUND_HALF_UP)
    doc = {
        "id": next_id(db, "purchases"),
        "customer_id": body.customer_id,
        "product_id": body.product_id,
        "card_id": body.card_id,
        "card_last4": card_last4,
        "quantity": body.quantity,
        "unit_price": to_decimal128(unit_price),
        "total": to_decimal128(total),
        "purchased_at": datetime.now(timezone.utc),
    }
    db.purchases.insert_one(doc)
    return {
        "purchase_id": doc["id"],
        "customer": {"id": customer["id"], "name": customer["name"]},
        "product": {"id": product["id"], "name": product["name"]},
        "card_last4": card_last4,
        "quantity": body.quantity,
        "unit_price": str(unit_price.quantize(CENTS)),
        "total": str(total),
        "purchased_at": iso(doc["purchased_at"]),
    }
