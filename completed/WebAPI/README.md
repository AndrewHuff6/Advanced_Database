# Web API Project: A Full-Stack Store Page

One page where an employee picks a customer, finds a product, and records a purchase. The page is plain HTML with
Alpine.js and Tailwind. It talks to a FastAPI server (`api.py`) that reads and writes MongoDB and keeps a Redis cache
in front of product searches.

> **Before submitting:** the walkthrough results and the Lighthouse score in section 3 came from automated runs in a
> sandbox. Repeat the walkthrough by hand on your own machine, re-run Lighthouse against `http://localhost:8000/`,
> and correct any number that differs.

## 1. How to run it

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1               # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                      # macOS/Linux: cp .env.example .env
```

**Database copy** (the app writes, so never point it at the original):

```bash
mongosh noidx_10k --eval 'db.getCollectionNames().forEach(c => db[c].aggregate([{ $out: { db: "noidx_10k_dev", coll: c } }]))'
```

**Environment variables** (in `.env`, defaults in parentheses): `MONGO_URL` (`mongodb://localhost:27017`),
`MONGO_DB` (`noidx_10k_dev`), `REDIS_URL` (`redis://localhost:6379/0`), `CACHE_SECONDS` (`60`).

**Start** (MongoDB and, optionally, Redis must be running; without Redis the app still works):

```powershell
uvicorn api:app --reload --port 8000
```

Open **http://localhost:8000/** (always through the server, never by double-clicking `index.html`).
Tests (no database needed): `pytest -v`.

**Assumed data model** (change the field names at the top of `api.py` if yours differ):
`customers {id, name, email, state, zip_code, cards[{card_number}]}`, `products {id, name, price: Decimal128}`,
`purchases {id, customer_id, product_id, card_id, card_last4, quantity, unit_price, total, purchased_at}`, `counters`.
A card's id is its own `card_id`/`id` field if it has one, otherwise `<customer id>-<position>` (for example `17-0`).

## 2. Feature checklist

| # | Feature | Done |
|---|---|---|
| 1 | Choose a customer from all customers | yes |
| 2 | Choose one of that customer's cards (last four digits only) | yes |
| 3 | See the 10 most recent purchases | yes |
| 4 | Search as you type, filter by price, sort | yes |
| 5 | Select a product: price and how often it was bought | yes |
| 6 | Quantity 1-10, estimated total, place the purchase | yes |
| 7 | Receipt with the server's total; history refreshes | yes |
| 8 | Register a new customer, who is then selected | yes |
| 9 | See HIT / MISS / OFF for each search | yes |
| 10 | Developer panel: change a price, which invalidates cached searches | yes |

| Activity | Done | How |
|---|---|---|
| A1 duplicate names distinguishable | yes | The dropdown shows `Dennis Allen · #17` |
| A2 history total | yes | "Total of the purchases listed" under the table, updated after a purchase |
| A3 friendlier validation messages | yes | "ZIP code has the wrong format." (labels, not field names or regexes) |
| A4 whole-word search | yes | Checkbox sends `whole=true`; server wraps the escaped text in `\b` |
| A5 Under $100 | yes | One click sets max price to 100 and searches |
| A6 Z-A sort | yes | `name_desc`, accepted by the server (`Literal`) and offered by the page |
| A7 min > max | yes | Message shown, **no request sent** (verified: 0 requests) |
| A8 `X-Cache-Key` header | yes | Sent by the server and shown under the search box |

Bonus items (stock, `monthly_sales`, photos, standardized responses) were **not** attempted.

## 3. UX notes

### Three design decisions

1. **Controls depend on each other, and the button explains itself.**
   *Before (a plain version of the page):* every control was always enabled, so you could press Place purchase with
   no card and only find out from a server error. *After:* the card list stays disabled until a customer is loaded,
   switching customers clears the old card, Place purchase is disabled with a reason beside it ("Choose a card."),
   and an order summary (customer, card, product, quantity, estimated total) sits right above the button. The button
   also disables while a purchase is in flight, so a double click cannot buy twice.
2. **Search says what state it is in.**
   *Before:* a blank list could mean "haven't searched", "searching", "no matches", or "the server failed". *After:*
   each has its own message; search waits 300 ms and needs 2 letters (with a hint); an older, slower response is
   thrown away so it can never replace a newer search; active filters are listed and one button resets them.
3. **Errors sit next to the field and keep what the user typed.**
   *Before:* a failed registration showed one red line and cleared nothing useful. *After:* "ZIP code has the wrong
   format." appears under the ZIP field, a duplicate email appears under Email, all other answers are kept, and
   messages are announced through `aria-live` / `role="alert"` regions. After a purchase, keyboard focus moves to the
   receipt so the result is not lost when the button disables.

### Walkthrough results

| Run | Result |
|---|---|
| Keyboard only | Passed: Tab/typeahead/Enter only. Customer (type "Dennis"), search, product, quantity, Place purchase, all reachable in order; focus outline visible; focus lands on the receipt. |
| Phone width (375 x 667) | Passed: page width equals viewport (0 px sideways overflow); smallest button is 44 px tall. |
| Slow network | Passed: with the 0-2 s random delay on and fast typing, the final list always matched the search box (an old "mou" response never replaced "monitor"). |
| API stopped | Passed: with every API request blocked, the page shows "Couldn't load customers: the server can't be reached..." and "Couldn't search: ..."; nothing fails silently. |
| Redis stopped | Passed: search still works (0.8 s) and shows "Cache: OFF (Redis unavailable; read from MongoDB)". |
| Bad input | Passed: bad ZIP gives a field-level 422 message, duplicate email a field-level 409 message, input kept. |
| axe-core accessibility scan | 0 violations on the receipt state and on the error state (axe is the engine Lighthouse uses; it is not the Lighthouse score). |
| **Lighthouse accessibility score** | **100 / 100** (Lighthouse 13.7.0, mobile emulation, accessibility category, initial page). The sandbox had no internet, so the two CDN scripts (Tailwind, Alpine) were served from local copies of the same files for this run. See `screenshots/06-lighthouse.png`. |

**One thing I would still improve:** the page cannot tell the user that a price was changed by someone else while they
are looking at it; a "price changed, refresh" notice (or an "Are you sure?" step before a quantity-10 order) would help.

### Screenshots

![Desktop start](screenshots/01-desktop-start.png)
![Receipt and history](screenshots/02-receipt.png)
![Field-level errors](screenshots/03-error-state.png)
![Phone width, 375 px](screenshots/04-phone-375.png)
![API stopped](screenshots/05-api-down.png)
![Lighthouse accessibility report](screenshots/06-lighthouse.png)

## 4. Checkpoint answers

**Lesson 06 (what runs where).** The browser runs the HTML, the Alpine state, and `fetch()`; it draws the page and
sends requests. The server runs FastAPI, talks to MongoDB and Redis, and holds the rules that must be trusted
(validation, pricing, ids). Anything in the browser can be edited by the user, so nothing important can live there.

**Lesson 08 (why clear stale data first).** When the user picks another customer, the old card and history are still on
screen until the new answer arrives. Someone could read the wrong history or buy with the previous customer's card.
Clearing first and showing "Loading" keeps the screen honest; the page also ignores a late response for a customer
who is no longer selected.

**Lesson 09 (browser validation).** Browser checks only run in the browser. `/docs`, `curl`, or a script can send any
JSON, and the user can change the page's JavaScript. The server is the only layer we control, so it must
validate everything (Pydantic does this here); browser validation is a convenience for honest users.

**Lesson 10 (two buyers, one last item).** If the server reads the stock and then writes it as two steps, both buyers
can read "1 left" and both succeed. The fix is one atomic conditional update (`update_one` with a stock check
that only matches while enough stock remains), so exactly one wins and the other gets a 409. The same idea is
why ids come from an atomic `$inc` on `counters`, not "highest id plus one".

**Lesson 12 (how an old response can win).** Requests are not guaranteed to finish in the order they started. If
"la" is slow and "lamp" is fast, the answer for "la" can arrive last and overwrite the correct list. The page
numbers each search, aborts the previous request, and ignores any answer that is not the latest.

**Lesson 13 (why sorts are validated).** The sort comes from the user. If it were passed straight into the query, a
user could sort by any field, such as `cards.card_number`, to probe data that should stay private or to
cause errors. The server accepts only four names (`Literal`) and maps each to a field itself, always adding `id` as a tie-breaker.

**Lesson 14 (expiration vs. invalidation).** Expiration removes a cached value after a timer (`CACHE_SECONDS`), so
stale data can be served until then. Invalidation marks it stale the moment the data changes: changing a price
bumps a version number that is part of every cache key, so old entries are never read again. The app uses both:
the version for correctness, the timer to clean up.

## 5. Design notes

* **Money is never a float:** `Decimal128` in MongoDB, `Decimal` in Python, a string in JSON, integer cents in the browser.
* **The server sets the price:** `POST /api/purchases` accepts only ids (customer, product, card) and a quantity
  (1-10); anything else in the body, including a browser-supplied total, is ignored.
* **Connections are made once** at startup. The Redis client uses 0.3 s timeouts so a dead Redis costs milliseconds.
* **The cache fails soft:** any Redis error becomes `X-Cache: OFF`. Cache keys contain the version and every
  parameter (percent-encoded, so they are safe in an HTTP header).
* **Safe input handling:** search text goes through `re.escape`; sort names are mapped to fields by the server; only
  `index.html` is served, never the code folder.
* **Cards:** the browser only ever receives the last four digits. New customers may be registered with a card number,
  which is stored the same way as the course data and never returned.
* **Tests:** 57 pytest tests (in-memory MongoDB and Redis stand-ins) cover every route, status code, and rule above.
  The browser walkthrough was run against a live server with real Redis and a stand-in MongoDB.
