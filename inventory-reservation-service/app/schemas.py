from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class ReservationStatus(str, Enum):
    pending = "PENDING"
    confirmed = "CONFIRMED"
    cancelled = "CANCELLED"
    expired = "EXPIRED"


class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=120)
    initial_stock: int = Field(ge=0, le=1_000_000)


class RestockRequest(BaseModel):
    quantity: int = Field(gt=0, le=1_000_000)


class ProductView(BaseModel):
    sku: str
    name: str
    total_stock: int
    reserved_stock: int
    available_stock: int
    created_at: datetime


class ReservationCreate(BaseModel):
    request_id: str = Field(min_length=1, max_length=100)
    sku: str = Field(min_length=1, max_length=50)
    quantity: int = Field(gt=0, le=100_000)
    hold_minutes: int = Field(default=15, ge=1, le=120)


class ReservationView(BaseModel):
    reservation_id: str
    request_id: str
    sku: str
    quantity: int
    status: ReservationStatus
    expires_at: datetime
    created_at: datetime
    updated_at: datetime


class ReservationCreateResult(ReservationView):
    replayed_request: bool

