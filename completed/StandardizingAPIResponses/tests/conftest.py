import os
import sys

import mongomock
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api  # noqa: E402
import db as dbmod  # noqa: E402


@pytest.fixture
def database():
    """A fresh in-memory MongoDB (mongomock): 12 lamps, 28 chairs, 2 customers."""
    d = mongomock.MongoClient()["shop_test"]
    dbmod.ensure_indexes(d)
    products = [{"id": 100 + i, "name": f"Lamp {i:02d}", "price": "24.99"} for i in range(1, 13)]
    products += [{"id": 200 + i, "name": f"Chair {i:02d}", "price": "59.99"} for i in range(1, 29)]
    d.products.insert_many(products)
    d.customers.insert_many(
        [
            {"id": 1, "name": "Ann", "email": "ann@example.com"},
            {"id": 2, "name": "Bob", "email": "bob@example.com"},
        ]
    )
    d.purchases.insert_many(
        [{"id": i, "customer_id": 1, "product_id": 101, "quantity": 1, "unit_price": "24.99"}
         for i in range(1, 4)]
    )
    return d


@pytest.fixture
def client(database):
    api.app.dependency_overrides[api.get_database] = lambda: database
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


ENVELOPE_KEYS = {"response_code", "error_response", "data", "total_size", "size", "offset", "limit"}
