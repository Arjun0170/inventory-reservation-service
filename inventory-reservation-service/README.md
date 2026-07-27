# Inventory Reservation Service

A compact FastAPI backend that reserves product stock before an order is
confirmed. It prevents two customers from being promised the same final unit,
supports safe request retries, and releases abandoned reservations after their
hold expires.

The project is intentionally small enough to run locally and read end to end.
It uses Python, FastAPI, SQLite, SQL, Pytest, and Docker.

## The problem

A normal inventory value is not enough when checkout takes time. If two
customers both see one item available, both can attempt to buy it. This service
adds a reservation step:

```text
Available stock
      |
      v
PENDING reservation --confirm--> CONFIRMED (stock is sold)
      |
      +--------------cancel-----> CANCELLED (stock is released)
      |
      +--------------timeout----> EXPIRED   (stock is released)
```

## Features

- Create, list, and restock products
- Reserve a quantity for a limited time
- Confirm or cancel reservations
- Automatically expire old pending reservations
- Reject reservations that exceed available stock
- Return the original result when a client safely retries the same request
- Protect the stock check and reservation write with one database transaction
- Validate request data with Pydantic
- Test normal, failure, expiry, retry, API, and concurrent-request behavior

## Run locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/seed.py
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs`.

## Example workflow

Create a product:

```bash
curl -X POST http://127.0.0.1:8000/products \
  -H "Content-Type: application/json" \
  -d '{"sku":"HEADPHONE-01","name":"Studio Headphones","initial_stock":10}'
```

Reserve three units:

```bash
curl -X POST http://127.0.0.1:8000/reservations \
  -H "Content-Type: application/json" \
  -d '{
    "request_id":"checkout-1001",
    "sku":"HEADPHONE-01",
    "quantity":3,
    "hold_minutes":15
  }'
```

Copy the returned `reservation_id`, then confirm it:

```bash
curl -X POST \
  http://127.0.0.1:8000/reservations/RESERVATION_ID/confirm
```

Inspect the remaining stock:

```bash
curl http://127.0.0.1:8000/products/HEADPHONE-01
```

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service health |
| `POST` | `/products` | Create a product |
| `GET` | `/products` | List products and stock |
| `GET` | `/products/{sku}` | Inspect one product |
| `POST` | `/products/{sku}/restock` | Add stock |
| `POST` | `/reservations` | Hold stock temporarily |
| `GET` | `/reservations` | List reservations |
| `GET` | `/reservations/{id}` | Inspect a reservation |
| `POST` | `/reservations/{id}/confirm` | Complete the purchase |
| `POST` | `/reservations/{id}/cancel` | Release the hold |

## Design decisions

### Available stock is calculated

The database stores total stock and pending reservations. Available stock is
calculated as:

```text
available stock = total stock - pending reserved stock
```

Avoiding a second stored `available_stock` value prevents two values from
drifting apart.

### Reservation creation is one database transaction

The service takes a SQLite write lock, checks the available quantity, and
inserts the reservation before releasing the lock. Concurrent requests cannot
both reserve the same final unit.

### Request IDs make retries safe

Network clients sometimes retry after losing a response. Reusing the same
`request_id` returns the original reservation instead of subtracting stock
twice.

### Expiry is deliberately simple

Pending reservations are marked expired whenever products or reservations are
read or changed. This avoids adding a background scheduler to a small project.

## Tests

The suite verifies:

- Overselling is rejected
- Retrying the same request does not reserve twice
- Confirming and cancelling have the correct stock effects
- Expired reservations release stock
- Concurrent reservation attempts preserve the stock limit
- The complete HTTP workflow works
- Invalid API input is rejected

## Limitations and next steps

- SQLite is appropriate for this demonstration, not a large multi-server
  deployment.
- Expiry is processed when the API is used rather than by a background worker.
- Authentication, payments, and order management are outside the project
  boundary.
- A production service would use a server database and operational monitoring.

