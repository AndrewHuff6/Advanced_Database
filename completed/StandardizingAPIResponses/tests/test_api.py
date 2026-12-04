import inspect

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

import api
import responses
from conftest import ENVELOPE_KEYS


def check_envelope(r):
    body = r.json()
    assert set(body) == ENVELOPE_KEYS
    assert body["response_code"] == r.status_code  # must agree with HTTP status
    return body


# ---------------------------------------------------------- products: list
def test_retrieve_products_standard_response(client):
    r = client.get("/api/products")
    body = check_envelope(r)
    assert r.status_code == 200
    assert body["error_response"] is None
    assert body["total_size"] == 40 and body["size"] == 40 == len(body["data"])
    assert body["offset"] == 0 and body["limit"] == 100


def test_limit_caps_records(client):
    body = check_envelope(client.get("/api/products?limit=5"))
    assert body["size"] == 5 == len(body["data"]) and body["limit"] == 5
    assert body["total_size"] == 40


def test_offset_skips_records(client):
    full = [p["id"] for p in client.get("/api/products?limit=100").json()["data"]]
    page = client.get("/api/products?limit=5&offset=5").json()
    assert [p["id"] for p in page["data"]] == full[5:10]
    assert page["offset"] == 5


def test_search_total_size_reflects_matches(client):
    body = client.get("/api/products?q=lamp").json()
    assert body["total_size"] == 12 and body["size"] == 12
    assert client.get("/api/products?q=LAMP").json()["total_size"] == 12  # case-insensitive


def test_search_with_regex_characters_is_literal(client):
    body = client.get("/api/products?q=(").json()
    assert body["total_size"] == 0 and body["data"] == []


def test_search_plus_pagination(client):
    body = client.get("/api/products?q=lamp&limit=5&offset=10").json()
    assert body["total_size"] == 12 and body["size"] == 2 and body["offset"] == 10


def test_offset_beyond_end_is_empty_not_error(client):
    r = client.get("/api/products?offset=1000")
    body = check_envelope(r)
    assert r.status_code == 200
    assert body["data"] == [] and body["size"] == 0
    assert body["total_size"] == 40 and body["offset"] == 1000


def test_paging_is_deterministic_with_duplicate_names(client, database):
    database.products.insert_many([{"id": 500 + i, "name": "Same", "price": "1.00"} for i in range(10)])
    seen = []
    for offset in range(0, 50, 3):
        seen += [p["id"] for p in client.get(f"/api/products?limit=3&offset={offset}").json()["data"]]
    assert len(seen) == len(set(seen)) == 50  # no repeats, nothing skipped


# ---------------------------------------------------------- products: one
def test_retrieve_one_product_is_dict(client):
    r = client.get("/api/products/101")
    body = check_envelope(r)
    assert isinstance(body["data"], dict) and body["data"]["id"] == 101
    assert "_id" not in body["data"]
    assert body["size"] == 1 and body["total_size"] == 1
    assert body["offset"] is None and body["limit"] is None


def test_nonexistent_product_404_standard_error(client):
    r = client.get("/api/products/999999")
    body = check_envelope(r)
    assert r.status_code == 404
    assert body == {
        "response_code": 404,
        "error_response": {"message": "Product 999999 not found"},
        "data": None, "total_size": None, "size": 0, "offset": None, "limit": None,
    }


# ---------------------------------------------------------- validation (422)
@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "limit=abc", "offset=x"])
def test_invalid_pagination_is_422(client, query):
    r = client.get(f"/api/products?{query}")
    body = check_envelope(r)
    assert r.status_code == 422
    assert body["data"] is None and body["error_response"]["message"]
    assert body["error_response"]["details"]["errors"]


def test_non_integer_path_id_is_422(client):
    assert client.get("/api/products/abc").status_code == 422


# ---------------------------------------------------------- customers
def test_customers_list_and_get(client):
    body = check_envelope(client.get("/api/customers"))
    assert body["size"] == 2 and body["total_size"] == 2 and body["limit"] == 100
    one = check_envelope(client.get("/api/customers/1"))
    assert one["data"]["name"] == "Ann" and one["size"] == 1
    assert client.get("/api/customers/99").status_code == 404


def test_customer_purchases(client):
    body = check_envelope(client.get("/api/customers/1/purchases"))
    assert body["size"] == 3 and body["total_size"] == 3
    assert check_envelope(client.get("/api/customers/2/purchases"))["data"] == []
    assert client.get("/api/customers/99/purchases").status_code == 404


def test_create_customer_201(client):
    r = client.post("/api/customers", json={"name": " Cara ", "email": "Cara@Example.com"})
    body = check_envelope(r)
    assert r.status_code == 201
    assert body["data"]["name"] == "Cara" and body["data"]["email"] == "cara@example.com"
    assert body["data"]["id"] == 3 and body["size"] == 1
    assert client.get("/api/customers/3").status_code == 200


def test_duplicate_email_409(client):
    r = client.post("/api/customers", json={"name": "Other", "email": "ANN@example.com"})
    body = check_envelope(r)
    assert r.status_code == 409 and body["data"] is None
    assert "already exists" in body["error_response"]["message"]


@pytest.mark.parametrize(
    "payload",
    [{}, {"name": "X"}, {"name": "", "email": "a@b.co"}, {"name": "X", "email": "not-an-email"}],
)
def test_invalid_customer_body_422(client, payload):
    r = client.post("/api/customers", json=payload)
    check_envelope(r)
    assert r.status_code == 422


# ---------------------------------------------------------- purchases
def test_create_purchase_201(client):
    r = client.post("/api/purchases", json={"customer_id": 1, "product_id": 101, "quantity": 2})
    body = check_envelope(r)
    assert r.status_code == 201
    assert body["data"]["quantity"] == 2 and body["data"]["unit_price"] == "24.99"
    assert client.get("/api/customers/1/purchases").json()["size"] == 4


def test_purchase_unknown_references_404(client):
    assert client.post("/api/purchases", json={"customer_id": 99, "product_id": 101}).status_code == 404
    assert client.post("/api/purchases", json={"customer_id": 1, "product_id": 9999}).status_code == 404


def test_purchase_invalid_body_422(client):
    r = client.post("/api/purchases", json={"customer_id": 1, "product_id": 101, "quantity": 0})
    assert r.status_code == 422
    assert client.post("/api/purchases", json={"customer_id": "x"}).status_code == 422


# ---------------------------------------------------------- other errors use the envelope too
def test_unknown_route_and_wrong_method(client):
    assert check_envelope(client.get("/api/nothing")).get("response_code") == 404
    r = client.delete("/api/products")
    assert r.status_code == 405 and check_envelope(r)["error_response"]["message"]


def test_database_down_is_503_without_details(database):
    def broken():
        raise ServerSelectionTimeoutError("mongodb://user:secret@host:27017 timed out")

    api.app.dependency_overrides[api.get_database] = broken
    try:
        r = TestClient(api.app).get("/api/products")
    finally:
        api.app.dependency_overrides.clear()
    assert r.status_code == 503 and check_envelope(r)
    assert "secret" not in r.text and "mongodb://" not in r.text


def test_unexpected_exception_is_500_without_traceback(database):
    def broken():
        raise RuntimeError("password=hunter2")

    api.app.dependency_overrides[api.get_database] = broken
    try:
        r = TestClient(api.app, raise_server_exceptions=False).get("/api/products")
    finally:
        api.app.dependency_overrides.clear()
    assert r.status_code == 500 and check_envelope(r)
    assert "hunter2" not in r.text and "Traceback" not in r.text


# ---------------------------------------------------------- the reusable builder itself
def test_success_builder_shapes():
    import json
    out = lambda resp: json.loads(resp.body)
    assert out(responses.success([1, 2, 3]))["size"] == 3
    assert out(responses.success([1, 2], total_size=43, offset=20, limit=2))["total_size"] == 43
    one = out(responses.success({"a": 1}))
    assert one["size"] == 1 and one["total_size"] == 1
    empty = out(responses.success([]))
    assert empty["data"] == [] and empty["size"] == 0
    assert responses.success({"a": 1}, status_code=201).status_code == 201


def test_responses_module_is_database_agnostic():
    """responses.py must not import any database driver."""
    import ast
    tree = ast.parse(inspect.getsource(responses))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert not imported & {"pymongo", "bson", "psycopg2", "sqlalchemy", "mongomock"}
