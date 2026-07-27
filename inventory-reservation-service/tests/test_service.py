from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.db import init_db
from app.errors import ConflictError
from app.service import (
    cancel_reservation,
    confirm_reservation,
    create_product,
    create_reservation,
    get_product,
    get_reservation,
)


NOW = datetime(2026, 7, 27, 12, 0, tzinfo=timezone.utc)


def new_database(tmp_path: Path) -> Path:
    database = tmp_path / "inventory.db"
    init_db(database)
    create_product("SKU-1", "Test Product", 10, database, NOW)
    return database


def test_reservation_prevents_overselling(tmp_path: Path):
    database = new_database(tmp_path)
    create_reservation("req-1", "SKU-1", 7, 15, database, NOW)

    with pytest.raises(ConflictError, match="Only 3 unit"):
        create_reservation("req-2", "SKU-1", 4, 15, database, NOW)

    product = get_product("SKU-1", database, NOW)
    assert product["reserved_stock"] == 7
    assert product["available_stock"] == 3


def test_same_request_id_does_not_reserve_twice(tmp_path: Path):
    database = new_database(tmp_path)

    first = create_reservation("retry-safe", "SKU-1", 4, 15, database, NOW)
    replay = create_reservation("retry-safe", "SKU-1", 4, 15, database, NOW)

    assert replay["reservation_id"] == first["reservation_id"]
    assert replay["replayed_request"] is True
    assert get_product("SKU-1", database, NOW)["reserved_stock"] == 4


def test_confirm_and_cancel_have_clear_stock_effects(tmp_path: Path):
    database = new_database(tmp_path)
    confirmed = create_reservation("req-confirm", "SKU-1", 3, 15, database, NOW)
    cancelled = create_reservation("req-cancel", "SKU-1", 2, 15, database, NOW)

    confirm_reservation(confirmed["reservation_id"], database, NOW)
    cancel_reservation(cancelled["reservation_id"], database, NOW)

    product = get_product("SKU-1", database, NOW)
    assert product == {
        "sku": "SKU-1",
        "name": "Test Product",
        "total_stock": 7,
        "reserved_stock": 0,
        "available_stock": 7,
        "created_at": NOW.isoformat(),
    }


def test_expired_hold_releases_stock(tmp_path: Path):
    database = new_database(tmp_path)
    reservation = create_reservation(
        "req-expire",
        "SKU-1",
        6,
        1,
        database,
        NOW,
    )

    later = NOW + timedelta(minutes=2)
    product = get_product("SKU-1", database, later)
    expired = get_reservation(reservation["reservation_id"], database, later)

    assert expired["status"] == "EXPIRED"
    assert product["available_stock"] == 10


def test_concurrent_requests_cannot_oversell(tmp_path: Path):
    database = new_database(tmp_path)

    def attempt(index: int) -> bool:
        try:
            create_reservation(
                f"concurrent-{index}",
                "SKU-1",
                3,
                15,
                database,
                NOW,
            )
            return True
        except ConflictError:
            return False

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(attempt, range(5)))

    assert sum(results) == 3
    product = get_product("SKU-1", database, NOW)
    assert product["reserved_stock"] == 9
    assert product["available_stock"] == 1

