from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, status
from fastapi.responses import JSONResponse

from app.db import init_db
from app.errors import DomainError
from app.schemas import (
    ProductCreate,
    ProductView,
    ReservationCreate,
    ReservationCreateResult,
    ReservationStatus,
    ReservationView,
    RestockRequest,
)
from app.service import (
    cancel_reservation,
    confirm_reservation,
    create_product,
    create_reservation,
    get_product,
    get_reservation,
    list_products,
    list_reservations,
    restock_product,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Inventory Reservation Service",
    description="Reserve stock safely before an order is confirmed.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(DomainError)
async def domain_error_handler(_, exc: DomainError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message},
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post(
    "/products",
    response_model=ProductView,
    status_code=status.HTTP_201_CREATED,
)
def add_product(product: ProductCreate):
    return create_product(
        product.sku,
        product.name,
        product.initial_stock,
    )


@app.get("/products", response_model=list[ProductView])
def products():
    return list_products()


@app.get("/products/{sku}", response_model=ProductView)
def product(sku: str):
    return get_product(sku)


@app.post("/products/{sku}/restock", response_model=ProductView)
def restock(sku: str, request: RestockRequest):
    return restock_product(sku, request.quantity)


@app.post(
    "/reservations",
    response_model=ReservationCreateResult,
    status_code=status.HTTP_201_CREATED,
)
def reserve(request: ReservationCreate):
    return create_reservation(
        request.request_id,
        request.sku,
        request.quantity,
        request.hold_minutes,
    )


@app.get("/reservations", response_model=list[ReservationView])
def reservations(
    reservation_status: ReservationStatus | None = Query(
        default=None,
        alias="status",
    ),
):
    return list_reservations(
        reservation_status.value if reservation_status else None
    )


@app.get("/reservations/{reservation_id}", response_model=ReservationView)
def reservation(reservation_id: str):
    return get_reservation(reservation_id)


@app.post(
    "/reservations/{reservation_id}/confirm",
    response_model=ReservationView,
)
def confirm(reservation_id: str):
    return confirm_reservation(reservation_id)


@app.post(
    "/reservations/{reservation_id}/cancel",
    response_model=ReservationView,
)
def cancel(reservation_id: str):
    return cancel_reservation(reservation_id)

