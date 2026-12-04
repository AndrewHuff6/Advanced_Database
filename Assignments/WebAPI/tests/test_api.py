import inspect
from pathlib import Path

import pytest
from bson.decimal128 import Decimal128

import api


# ------------------------------------------------------------------ page
def test_page_served_and_code_is_not(client):
    r = client.get("/")
    assert r.status_code == 200 and '<html lang="en">' in r.text
    for path in ("/api.py", "/.env", "/index.html", "/tests/conftest.py"):
        assert client.get(path).status_code == 404, path


def test_api_does_not_mount_static_files():
    assert "StaticFiles" not in inspect.getsource(api)


# ------------------------------------------------------------------ customers
def test_customers_sorted_minimal_fields(client):
    rows = client.get("/api/customers").json()
    assert [r["name"] for r in rows] == ["Alice Zed", "Dennis Allen", "Dennis Allen", "Dennis Allen"]
    assert all(set(r) == {"id", "name"} for r in rows)
    assert len({r["id"] for r in rows}) == 4  # duplicate names are told apart by id


def test_customer_detail_exposes_last_four_only(client):
    r = client.get("/api/customers/1")
    body = r.json()
    assert r.status_code == 200
    assert body["cards"] == [{"id": "1-0", "last4": "1111"}, {"id": "1-1", "last4": "0004"}]
    assert "4111111111111111" not in r.text and "card_number" not in r.text


def test_customer_404_and_422(client):
    assert client.get("/api/customers/999").status_code == 404
    assert client.get("/api/customers/abc").status_code == 422


def test_purchases_ten_newest_first(client):
    rows = client.get("/api/customers/1/purchases").json()
    assert len(rows) == 10
    dates = [r["purchased_at"] for r in rows]
    assert dates == sorted(dates, reverse=True)
    ids_for_tie = [r["id"] for r in rows if r["purchased_at"][:16] == rows[0]["purchased_at"][:16]]
    assert ids_for_tie == sorted(ids_for_tie, reverse=True)  # tie-breaker
    assert all(isinstance(r["total"], str) and r["product_name"] for r in rows)
    assert rows[0]["purchased_at"].endswith("+00:00")  # marked UTC for the browser


def test_purchases_empty_and_404(client):
    assert client.get("/api/customers/4/purchases").json() == []
    assert client.get("/api/customers/999/purchases").status_code == 404


# ------------------------------------------------------------------ product search
def names(client, query=""):
    r = client.get("/api/products" + query)
    assert r.status_code == 200, r.text
    return [p["name"] for p in r.json()]


def test_search_is_case_insensitive_and_returns_money_strings(client):
    r = client.get("/api/products?q=LAMP")
    assert sorted(p["name"] for p in r.json()) == ["Desk Lamp", "Floor Lamp"]
    assert all(isinstance(p["price"], str) for p in r.json())
    assert set(r.json()[0]) == {"id", "name", "price"}


def test_whole_word_search(client):
    assert sorted(names(client, "?q=key")) == ["Key Ring", "Keyboard"]
    assert names(client, "?q=key&whole=true") == ["Key Ring"]
    assert names(client, "?q=keyboard&whole=true") == ["Keyboard"]


def test_regex_characters_are_plain_text(client):
    assert names(client, "?q=.*") == []
    assert names(client, "?q=(") == []


def test_price_filters(client):
    assert sorted(names(client, "?min_price=24.99&max_price=99.99")) == ["Desk Lamp", "Floor Lamp", "Keyboard"]
    assert names(client, "?max_price=1") == ["Mouse"]


@pytest.mark.parametrize("sort,first", [("name", "Desk Lamp"), ("name_desc", "Mouse"),
                                         ("price", "Mouse"), ("price_desc", "Monitor")])
def test_sorts(client, sort, first):
    assert names(client, f"?sort={sort}")[0] == first


def test_limit_applies(client):
    assert len(names(client, "?limit=2")) == 2


@pytest.mark.parametrize("query", ["sort=name;drop", "sort=cards.card_number", "limit=0", "limit=101",
                                    "min_price=abc", "min_price=-1", "max_price=x", "min_price=10&max_price=5"])
def test_bad_search_params_422(client, query):
    assert client.get("/api/products?" + query).status_code == 422


# ------------------------------------------------------------------ cache
def test_cache_miss_then_hit_with_key_header(client):
    first = client.get("/api/products?q=lamp")
    second = client.get("/api/products?q=lamp")
    assert first.headers["X-Cache"] == "MISS" and second.headers["X-Cache"] == "HIT"
    assert first.json() == second.json()
    assert first.headers["X-Cache-Key"] == second.headers["X-Cache-Key"].strip()
    assert client.get("/api/products?q=mouse").headers["X-Cache-Key"] != first.headers["X-Cache-Key"]


def test_cache_key_is_header_safe_for_unicode(client):
    r = client.get("/api/products?q=caf\u00e9")
    assert r.status_code == 200 and r.headers["X-Cache-Key"].isascii()


def test_price_change_invalidates_cached_searches(client):
    client.get("/api/products?q=mouse")
    assert client.get("/api/products?q=mouse").headers["X-Cache"] == "HIT"
    assert client.patch("/api/products/6/price", json={"price": "1.25"}).status_code == 200
    after = client.get("/api/products?q=mouse")
    assert after.headers["X-Cache"] == "MISS" and after.json()[0]["price"] == "1.25"


def test_redis_down_still_works(client_no_redis):
    r = client_no_redis.get("/api/products?q=lamp")
    assert r.status_code == 200 and r.headers["X-Cache"] == "OFF" and len(r.json()) == 2
    assert client_no_redis.patch("/api/products/6/price", json={"price": "2.00"}).status_code == 200


# ------------------------------------------------------------------ product detail / price
def test_product_detail_counts_and_is_not_cached(client):
    before = client.get("/api/products/1").json()
    assert before["purchase_count"] == 2 and before["price"] == "49.99"
    client.post("/api/purchases", json={"customer_id": 1, "product_id": 1, "card_id": "1-0", "quantity": 1})
    assert client.get("/api/products/1").json()["purchase_count"] == 3


def test_product_404_422(client):
    assert client.get("/api/products/999").status_code == 404
    assert client.get("/api/products/abc").status_code == 422


def test_change_price_stores_decimal128(client, database):
    r = client.patch("/api/products/1/price", json={"price": "12.30"})
    assert r.status_code == 200 and r.json()["price"] == "12.30"
    assert isinstance(database.products.find_one({"id": 1})["price"], Decimal128)


@pytest.mark.parametrize("payload", [{"price": "0"}, {"price": "-5"}, {"price": "abc"}, {"price": "1.234"}, {}])
def test_change_price_validation(client, payload):
    assert client.patch("/api/products/1/price", json=payload).status_code == 422


def test_change_price_404(client):
    assert client.patch("/api/products/999/price", json={"price": "5.00"}).status_code == 404


# ------------------------------------------------------------------ register customer
GOOD = {"name": "Cara Diaz", "email": "Cara@Example.com", "state": "tx", "zip_code": "76301"}


def test_register_customer_201_and_atomic_ids(client):
    a = client.post("/api/customers", json=GOOD)
    b = client.post("/api/customers", json={**GOOD, "email": "other@example.com"})
    assert a.status_code == 201 and set(a.json()) == {"id", "name"}
    assert a.json()["id"] == 5 and b.json()["id"] == 6
    assert client.get(f"/api/customers/{a.json()['id']}").json()["state"] == "TX"


def test_register_duplicate_email_409(client):
    client.post("/api/customers", json=GOOD)
    r = client.post("/api/customers", json={**GOOD, "email": "CARA@example.com"})
    assert r.status_code == 409 and "already exists" in r.json()["detail"]


@pytest.mark.parametrize("change", [{"zip_code": "ABCDE"}, {"state": "Texas"}, {"email": "nope"},
                                     {"name": ""}, {"card_number": "123"}])
def test_register_validation_422(client, change):
    r = client.post("/api/customers", json={**GOOD, **change})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == next(iter(change))


def test_register_missing_fields_422(client):
    assert client.post("/api/customers", json={}).status_code == 422


def test_registered_card_is_usable_but_never_returned(client):
    c = client.post("/api/customers", json={**GOOD, "card_number": "4444 4444-4444 4444"}).json()
    detail = client.get(f"/api/customers/{c['id']}")
    assert detail.json()["cards"] == [{"id": f"{c['id']}-0", "last4": "4444"}] and "4444444444444444" not in detail.text
    buy = client.post("/api/purchases", json={"customer_id": c["id"], "product_id": 2, "card_id": f"{c['id']}-0", "quantity": 1})
    assert buy.status_code == 201


# ------------------------------------------------------------------ purchases
def buy(client, **over):
    body = {"customer_id": 1, "product_id": 6, "card_id": "1-0", "quantity": 3}
    return client.post("/api/purchases", json={**body, **over})


def test_purchase_201_receipt_and_server_side_price(client, database):
    r = buy(client, total="0.01", unit_price="0.01")  # browser-supplied money is ignored
    body = r.json()
    assert r.status_code == 201
    assert body["unit_price"] == "0.10" and body["total"] == "0.30"  # Decimal: 0.10 * 3, never a float
    assert body["customer"]["name"] == "Dennis Allen" and body["card_last4"] == "1111"
    saved = database.purchases.find_one({"id": body["purchase_id"]})
    assert isinstance(saved["total"], Decimal128) and isinstance(saved["unit_price"], Decimal128)
    assert client.get("/api/customers/1/purchases").json()[0]["id"] == body["purchase_id"]


def test_purchase_ids_are_sequential(client):
    assert buy(client).json()["purchase_id"] == 13 and buy(client).json()["purchase_id"] == 14


def test_purchase_unknown_ids_404(client):
    assert buy(client, customer_id=999).status_code == 404
    assert buy(client, product_id=999).status_code == 404


def test_purchase_body_takes_ids_and_quantity_only(client):
    assert set(api.PurchaseIn.model_fields) == {"customer_id", "product_id", "card_id", "quantity"}
    assert buy(client, card_id="1-99").status_code == 400  # a card id that does not exist


def test_purchase_someone_elses_card_400(client):
    r = buy(client, card_id="2-0")  # that card belongs to customer 2
    assert r.status_code == 400 and "does not belong" in r.json()["detail"]


@pytest.mark.parametrize("change", [{"quantity": 0}, {"quantity": 11}, {"quantity": "x"},
                                     {"card_id": ""}, {"customer_id": "x"}])
def test_purchase_validation_422(client, change):
    assert buy(client, **change).status_code == 422


def test_money_is_never_a_json_number(client):
    receipt = buy(client).json()
    for field in ("unit_price", "total"):
        assert isinstance(receipt[field], str)
    assert all(isinstance(p["price"], str) for p in client.get("/api/products").json())
