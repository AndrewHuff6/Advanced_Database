# HTTP examples

Representative responses captured by running the API through FastAPI's `TestClient` against an in-memory MongoDB (`mongomock`) loaded with 12 lamps and 28 chairs. Each response's `response_code` matches its HTTP status. To capture the same evidence against your real MongoDB, run the `curl` commands in the README and paste the output here.

## Retrieve products with limit=2

`GET /api/products?limit=2` -> **HTTP 200**

```json
{
  "response_code": 200,
  "error_response": null,
  "data": [
    {
      "id": 201,
      "name": "Chair 01",
      "price": "59.99"
    },
    {
      "id": 202,
      "name": "Chair 02",
      "price": "59.99"
    }
  ],
  "total_size": 40,
  "size": 2,
  "offset": 0,
  "limit": 2
}
```

## Search with pagination (12 lamps, offset 10)

`GET /api/products?q=lamp&limit=5&offset=10` -> **HTTP 200**

```json
{
  "response_code": 200,
  "error_response": null,
  "data": [
    {
      "id": 111,
      "name": "Lamp 11",
      "price": "24.99"
    },
    {
      "id": 112,
      "name": "Lamp 12",
      "price": "24.99"
    }
  ],
  "total_size": 12,
  "size": 2,
  "offset": 10,
  "limit": 5
}
```

## Offset beyond the end

`GET /api/products?q=lamp&offset=500` -> **HTTP 200**

```json
{
  "response_code": 200,
  "error_response": null,
  "data": [],
  "total_size": 12,
  "size": 0,
  "offset": 500,
  "limit": 100
}
```

## One existing product

`GET /api/products/101` -> **HTTP 200**

```json
{
  "response_code": 200,
  "error_response": null,
  "data": {
    "id": 101,
    "name": "Lamp 01",
    "price": "24.99"
  },
  "total_size": 1,
  "size": 1,
  "offset": null,
  "limit": null
}
```

## Nonexistent product (404)

`GET /api/products/999999` -> **HTTP 404**

```json
{
  "response_code": 404,
  "error_response": {
    "message": "Product 999999 not found"
  },
  "data": null,
  "total_size": null,
  "size": 0,
  "offset": null,
  "limit": null
}
```

## Invalid pagination (422)

`GET /api/products?limit=0` -> **HTTP 422**

```json
{
  "response_code": 422,
  "error_response": {
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "field": "query.limit",
          "message": "Input should be greater than or equal to 1",
          "type": "greater_than_equal"
        }
      ]
    }
  },
  "data": null,
  "total_size": null,
  "size": 0,
  "offset": null,
  "limit": null
}
```

## Create a customer (201)

`POST /api/customers` body `{"name": "Cara", "email": "cara@example.com"}` -> **HTTP 201**

```json
{
  "response_code": 201,
  "error_response": null,
  "data": {
    "id": 2,
    "name": "Cara",
    "email": "cara@example.com"
  },
  "total_size": 1,
  "size": 1,
  "offset": null,
  "limit": null
}
```

## Duplicate customer email (409)

`POST /api/customers` body `{"name": "Cara Again", "email": "cara@example.com"}` -> **HTTP 409**

```json
{
  "response_code": 409,
  "error_response": {
    "message": "A customer with email cara@example.com already exists"
  },
  "data": null,
  "total_size": null,
  "size": 0,
  "offset": null,
  "limit": null
}
```

## Invalid request body (422)

`POST /api/customers` body `{"name": "", "email": "nope"}` -> **HTTP 422**

```json
{
  "response_code": 422,
  "error_response": {
    "message": "Request validation failed",
    "details": {
      "errors": [
        {
          "field": "body.name",
          "message": "String should have at least 1 character",
          "type": "string_too_short"
        },
        {
          "field": "body.email",
          "message": "String should match pattern '^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$'",
          "type": "string_pattern_mismatch"
        }
      ]
    }
  },
  "data": null,
  "total_size": null,
  "size": 0,
  "offset": null,
  "limit": null
}
```
