"""MongoDB connection and database helpers (no response formatting here)."""
import os

from pymongo import MongoClient, ReturnDocument
from pymongo.errors import PyMongoError

try:  # optional: load MONGO_URI / MONGO_DB from a .env file
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "shop")

_client = None
_indexes_ready = False


def ensure_indexes(db):
    """Unique ids and emails; index for the sorted product listing."""
    for call in (
        lambda: db.products.create_index("id", unique=True),
        lambda: db.customers.create_index("id", unique=True),
        lambda: db.customers.create_index("email", unique=True),
        lambda: db.purchases.create_index("id", unique=True),
        lambda: db.purchases.create_index("customer_id"),
        lambda: db.products.create_index([("name", 1), ("id", 1)]),
    ):
        try:
            call()
        except PyMongoError:
            pass  # e.g. existing duplicate data; the API still checks in code


def get_database():
    """FastAPI dependency: returns the database (tests override this)."""
    global _client, _indexes_ready
    if _client is None:
        _client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    db = _client[MONGO_DB]
    if not _indexes_ready:
        ensure_indexes(db)
        _indexes_ready = True
    return db


def next_id(db, collection_name):
    """Atomic auto-increment id, starting after the highest existing id."""
    top = db[collection_name].find_one({}, sort=[("id", -1)], projection={"id": 1, "_id": 0})
    db.counters.update_one(
        {"_id": collection_name},
        {"$setOnInsert": {"seq": top["id"] if top else 0}},
        upsert=True,
    )
    doc = db.counters.find_one_and_update(
        {"_id": collection_name},
        {"$inc": {"seq": 1}},
        return_document=ReturnDocument.AFTER,
    )
    return doc["seq"]
