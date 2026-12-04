"""Fill MongoDB with sample data. Skip this if your instructor supplied a database."""
import random

from db import MONGO_DB, MONGO_URI, ensure_indexes
from pymongo import MongoClient

random.seed(7)
ADJ = ["Desk", "Floor", "Kitchen", "Garden", "Reading", "Bedside", "Office", "Travel"]
ITEM = ["Chair", "Lamp", "Fan", "Microwave", "Table", "Shelf", "Heater", "Mirror"]

db = MongoClient(MONGO_URI)[MONGO_DB]
for name in ("products", "customers", "purchases", "counters"):
    db[name].drop()

db.products.insert_many(
    [
        {"id": 100 + i, "name": f"{random.choice(ADJ)} {random.choice(ITEM)}",
         "price": f"{random.uniform(5, 400):.2f}"}
        for i in range(1, 1001)
    ]
)
db.customers.insert_many(
    [{"id": i, "name": f"Customer {i}", "email": f"customer{i}@example.com"} for i in range(1, 51)]
)
ensure_indexes(db)
print(f"Seeded 1000 products and 50 customers into {MONGO_DB}.")
