# Standardizing REST API Responses

Every endpoint of the shop API (FastAPI + MongoDB) returns the same JSON envelope, including errors.

```json
{
  "response_code": 200,
  "error_response": null,
  "data": [ ... ],
  "total_size": 43,
  "size": 10,
  "offset": 20,
  "limit": 10
}
```

## Files

| File | Purpose |
|---|---|
| `responses.py` | The reusable response mechanism: `success()`, `error()`, `build_response()`, `ApiError`, and the exception handlers. Knows nothing about MongoDB. |
| `api.py` | The FastAPI app and all endpoints. Queries the database, then hands plain data to `responses.py`. |
| `db.py` | MongoDB connection, index creation, and the atomic id counter. |
| `index.html` | Browser page that lists products with search and paging (updated for the new envelope). |
| `seed_data.py` | Optional: loads sample data (1,000 products, 50 customers). |
| `tests/` | 32 automated tests (pytest, in-memory `mongomock`). |
| `evidence/` | `pytest_output.txt` and `http_examples.md` (real responses). |

## How to run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                # macOS/Linux: cp .env.example .env
docker run -d --name mongo-lab -p 27017:27017 mongo:7   # or use your own MongoDB
python seed_data.py                   # only if you were not given a database
pytest -v                             # automated tests (no MongoDB needed)
uvicorn api:app --reload --port 8000
```

Open <http://localhost:8000/docs> (interactive docs) or <http://localhost:8000/> (browser page).

Try it with `curl` (on Windows PowerShell use `curl.exe`):

```
curl "http://localhost:8000/api/products?q=lamp&limit=5&offset=10"
curl http://localhost:8000/api/products/999999
curl "http://localhost:8000/api/products?limit=0"
curl -X POST http://localhost:8000/api/customers -H "Content-Type: application/json" -d "{\"name\":\"Cara\",\"email\":\"cara@example.com\"}"
```

Run the last command twice to see the `409`.

## Endpoints

| Endpoint | Result |
|---|---|
| `GET /api/products?q=&limit=100&offset=0` | Paginated list (`limit` 1-100, `offset` >= 0) |
| `GET /api/products/{id}` | One product (`data` is a dictionary) |
| `GET /api/customers` | Customer list (existing `limit` kept, no offset) |
| `GET /api/customers/{id}` | One customer |
| `GET /api/customers/{id}/purchases` | Purchase list for that customer |
| `POST /api/customers` | `201`; duplicate email gives `409` |
| `POST /api/purchases` | `201`; unknown customer or product gives `404` |

## Design questions

**Why a function rather than a class or Pydantic model?** The envelope is just a dictionary with seven keys, and the only thing that varies is the data and the pagination numbers, so a few small functions are the simplest thing that works (the assignment asks for simplicity over elaborate hierarchies). `build_response()` is the only place the shape is defined. `success()` and `error()` wrap it in a FastAPI `JSONResponse` so an endpoint can choose the HTTP status (for example 201). A Pydantic response model would also work, but it forces every error path through `response_model` and makes `data` awkward to type because it can be a list, a dictionary, or null.

**How does it avoid repeated code?** Endpoints never build the envelope. They end with one line such as `return success(rows, total_size=total, offset=offset, limit=limit)`. For failures they `raise ApiError(404, "...")`. Exception handlers registered once in `api.py` convert `ApiError`, FastAPI's `RequestValidationError` (422), Starlette's `HTTPException` (unknown route 404, wrong method 405), database outages (503), and unexpected exceptions (500) into the same envelope. `success()` calculates `size` from the data, so endpoints cannot report the wrong value. A new endpoint needs no formatting code.

**What is the difference between `total_size` and `size`?** `total_size` is how many records match the query before pagination, and it comes from a separate `count_documents()` call that uses the same filter as the data query. `size` is how many records are in `data` on this page. With 43 matches and `limit=10&offset=40`, `total_size` is 43 and `size` is 3.

**What happens when the offset exceeds the number of matches?** The request succeeds with HTTP 200 and `data: []`, `size: 0`, and `total_size` still showing the real count (for example, `offset=500` with 12 matches). It is not an error, because an empty page is a valid result. A client can use `total_size` to see that it went past the end.

**What would change for PostgreSQL?** `responses.py` would not change at all, because it receives plain Python values and imports no database driver (a test enforces this). Only the query code in `api.py` and `db.py` would change: `skip/limit` becomes `LIMIT ... OFFSET ...`, `count_documents` becomes `SELECT COUNT(*)` with the same `WHERE`, the regex search becomes `ILIKE` with a bound parameter, the unique index becomes a `UNIQUE` constraint (catching `psycopg2.errors.UniqueViolation` instead of `DuplicateKeyError`), and the auto-increment counter becomes a `SERIAL` or identity column.

## Other design decisions

* **Pagination is done by the database.** `find(filter).sort(...).skip(offset).limit(limit)`; nothing is sliced in Python.
* **Deterministic order:** products are sorted by `name` and then `id`, so equal names never move between pages (a test pages through ten identical names and checks there are no repeats or gaps).
* **Safe search:** user text goes through `re.escape` before being used in a MongoDB regex.
* **Errors expose nothing internal.** Database errors become a fixed `"Database unavailable"` message and unexpected errors a fixed `"Internal server error"`; tests confirm a fake password and a traceback never reach the client.
* **Duplicate emails** are checked in code and guarded by a unique index (emails are stored lowercase).
* **Document structure is unchanged.** `_id` is removed and `Decimal128` prices are converted to strings only when building the response.

## Client-side changes (`index.html`)

Any client that used to treat the response body as a bare array must now read `body.data`. `index.html` was updated to: use `body.data` for the rows, use `body.total_size` and `body.offset` for the "Showing 1-10 of 43" text and the Next/Previous buttons, and show `body.error_response.message` when `error_response` is not null. Any other JavaScript that calls `/api/...` needs the same two changes.

## Testing evidence

`evidence/pytest_output.txt` is the output of `pytest -v` (32 tests passing); the tests cover every row of the assignment's test table plus the 404, 409, 422, 503, and 500 paths. `evidence/http_examples.md` shows representative responses. Both were produced with an in-memory MongoDB (`mongomock`), so the test suite runs without installing MongoDB. Run the `curl` commands above against your real database to confirm the same behaviour.
