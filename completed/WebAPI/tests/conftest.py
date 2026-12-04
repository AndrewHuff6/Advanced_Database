import numbers
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import fakeredis
import mongomock
import pytest
import redis
from bson.decimal128 import Decimal128
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import api  # noqa: E402

# mongomock cannot compare Decimal128 values (real MongoDB can). Teach it, for tests only.
numbers.Number.register(Decimal128)
for _op in ("lt", "le", "gt", "ge"):
    setattr(
        Decimal128, f"__{_op}__",
        lambda a, b, _op=_op: getattr(a.to_decimal(), f"__{_op}__")(
            b.to_decimal() if isinstance(b, Decimal128) else b),
    )

D = lambda s: Decimal128(Decimal(s))


@pytest.fixture
def database():
    d = mongomock.MongoClient()["store_test"]
    d.customers.insert_many([
        {"id": 1, "name": "Dennis Allen", "email": "d1@example.com", "state": "TX", "zip_code": "76301",
         "cards": [{"card_number": "4111111111111111"}, {"card_number": "5500000000000004"}]},
        {"id": 2, "name": "Dennis Allen", "email": "d2@example.com", "state": "CA", "zip_code": "90001",
         "cards": [{"card_number": "4222222222222222"}]},
        {"id": 3, "name": "Dennis Allen", "email": "d3@example.com", "state": "NY", "zip_code": "10001", "cards": []},
        {"id": 4, "name": "Alice Zed", "email": "alice@example.com", "state": "WA", "zip_code": "98101",
         "cards": [{"card_number": "4333333333333333"}]},
    ])
    d.products.insert_many([
        {"id": 1, "name": "Keyboard", "price": D("49.99")},
        {"id": 2, "name": "Key Ring", "price": D("3.50")},
        {"id": 3, "name": "Desk Lamp", "price": D("24.99")},
        {"id": 4, "name": "Floor Lamp", "price": D("99.99")},
        {"id": 5, "name": "Monitor", "price": D("199.00")},
        {"id": 6, "name": "Mouse", "price": D("0.10")},
    ])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    d.purchases.insert_many(  # 12 purchases for customer 1, two share a timestamp
        [{"id": i, "customer_id": 1, "product_id": 1 + i % 6, "quantity": 1,
          "unit_price": D("1.00"), "total": D("1.00"), "purchased_at": now - timedelta(days=20 - i)}
         for i in range(1, 12)]
        + [{"id": 12, "customer_id": 1, "product_id": 1, "quantity": 2, "unit_price": D("49.99"),
            "total": D("99.98"), "purchased_at": now - timedelta(days=9)}]
    )
    return d


@pytest.fixture
def cache():
    return fakeredis.FakeRedis()


@pytest.fixture
def client(database, cache):
    api.app.dependency_overrides[api.get_db] = lambda: database
    api.app.dependency_overrides[api.get_cache] = lambda: cache
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


@pytest.fixture
def client_no_redis(database):
    """Redis is unreachable: the API must keep working."""
    dead = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2, socket_timeout=0.2)
    api.app.dependency_overrides[api.get_db] = lambda: database
    api.app.dependency_overrides[api.get_cache] = lambda: dead
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()
