import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.db import connect
from app.errors import ConflictError, NotFoundError


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def expire_pending(
    connection: sqlite3.Connection,
    now: datetime,
) -> int:
    cursor = connection.execute(
        """
        UPDATE reservations
        SET status = 'EXPIRED', updated_at = ?
        WHERE status = 'PENDING' AND expires_at <= ?
        """,
        (as_utc_iso(now), as_utc_iso(now)),
    )
    return cursor.rowcount


def create_product(
    sku: str,
    name: str,
    initial_stock: int,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO products(sku, name, total_stock, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (sku, name, initial_stock, as_utc_iso(current_time)),
            )
            connection.commit()
        except sqlite3.IntegrityError as exc:
            connection.rollback()
            raise ConflictError(f"Product '{sku}' already exists") from exc
    return get_product(sku, path, current_time)


def _product_view(
    connection: sqlite3.Connection,
    sku: str,
) -> dict:
    row = connection.execute(
        """
        SELECT
            p.sku,
            p.name,
            p.total_stock,
            p.created_at,
            COALESCE(SUM(
                CASE WHEN r.status = 'PENDING' THEN r.quantity ELSE 0 END
            ), 0) AS reserved_stock
        FROM products p
        LEFT JOIN reservations r ON r.sku = p.sku
        WHERE p.sku = ?
        GROUP BY p.sku, p.name, p.total_stock, p.created_at
        """,
        (sku,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Product '{sku}' was not found")
    return {
        "sku": row["sku"],
        "name": row["name"],
        "total_stock": row["total_stock"],
        "reserved_stock": row["reserved_stock"],
        "available_stock": row["total_stock"] - row["reserved_stock"],
        "created_at": row["created_at"],
    }


def get_product(
    sku: str,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            product = _product_view(connection, sku)
            connection.commit()
            return product
        except Exception:
            connection.rollback()
            raise


def list_products(
    path: Path | None = None,
    now: datetime | None = None,
) -> list[dict]:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            skus = [
                row["sku"]
                for row in connection.execute(
                    "SELECT sku FROM products ORDER BY sku"
                ).fetchall()
            ]
            products = [_product_view(connection, sku) for sku in skus]
            connection.commit()
            return products
        except Exception:
            connection.rollback()
            raise


def restock_product(
    sku: str,
    quantity: int,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            cursor = connection.execute(
                """
                UPDATE products
                SET total_stock = total_stock + ?
                WHERE sku = ?
                """,
                (quantity, sku),
            )
            if cursor.rowcount == 0:
                raise NotFoundError(f"Product '{sku}' was not found")
            product = _product_view(connection, sku)
            connection.commit()
            return product
        except Exception:
            connection.rollback()
            raise


def _reservation_view(row: sqlite3.Row) -> dict:
    return {
        "reservation_id": row["reservation_id"],
        "request_id": row["request_id"],
        "sku": row["sku"],
        "quantity": row["quantity"],
        "status": row["status"],
        "expires_at": row["expires_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _find_reservation(
    connection: sqlite3.Connection,
    reservation_id: str,
) -> sqlite3.Row:
    row = connection.execute(
        """
        SELECT * FROM reservations
        WHERE reservation_id = ?
        """,
        (reservation_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Reservation '{reservation_id}' was not found")
    return row


def create_reservation(
    request_id: str,
    sku: str,
    quantity: int,
    hold_minutes: int,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    expires_at = current_time + timedelta(minutes=hold_minutes)

    with connect(path) as connection:
        try:
            # The write lock keeps the stock check and insert in one safe step.
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)

            previous = connection.execute(
                "SELECT * FROM reservations WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            if previous is not None:
                if previous["sku"] != sku or previous["quantity"] != quantity:
                    raise ConflictError(
                        "request_id was already used with different reservation data"
                    )
                result = _reservation_view(previous)
                result["replayed_request"] = True
                connection.commit()
                return result

            product = _product_view(connection, sku)
            if quantity > product["available_stock"]:
                raise ConflictError(
                    f"Only {product['available_stock']} unit(s) are available"
                )

            reservation_id = str(uuid.uuid4())
            timestamp = as_utc_iso(current_time)
            connection.execute(
                """
                INSERT INTO reservations(
                    reservation_id, request_id, sku, quantity, status,
                    expires_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'PENDING', ?, ?, ?)
                """,
                (
                    reservation_id,
                    request_id,
                    sku,
                    quantity,
                    as_utc_iso(expires_at),
                    timestamp,
                    timestamp,
                ),
            )
            row = _find_reservation(connection, reservation_id)
            result = _reservation_view(row)
            result["replayed_request"] = False
            connection.commit()
            return result
        except Exception:
            connection.rollback()
            raise


def get_reservation(
    reservation_id: str,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            result = _reservation_view(
                _find_reservation(connection, reservation_id)
            )
            connection.commit()
            return result
        except Exception:
            connection.rollback()
            raise


def list_reservations(
    status: str | None = None,
    path: Path | None = None,
    now: datetime | None = None,
) -> list[dict]:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            if status:
                rows = connection.execute(
                    """
                    SELECT * FROM reservations
                    WHERE status = ?
                    ORDER BY created_at DESC
                    """,
                    (status,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM reservations
                    ORDER BY created_at DESC
                    """
                ).fetchall()
            result = [_reservation_view(row) for row in rows]
            connection.commit()
            return result
        except Exception:
            connection.rollback()
            raise


def confirm_reservation(
    reservation_id: str,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            reservation = _find_reservation(connection, reservation_id)

            if reservation["status"] == "CONFIRMED":
                connection.commit()
                return _reservation_view(reservation)
            if reservation["status"] != "PENDING":
                raise ConflictError(
                    f"Cannot confirm a {reservation['status']} reservation"
                )

            cursor = connection.execute(
                """
                UPDATE products
                SET total_stock = total_stock - ?
                WHERE sku = ? AND total_stock >= ?
                """,
                (
                    reservation["quantity"],
                    reservation["sku"],
                    reservation["quantity"],
                ),
            )
            if cursor.rowcount == 0:
                raise ConflictError("Stock changed before confirmation")

            connection.execute(
                """
                UPDATE reservations
                SET status = 'CONFIRMED', updated_at = ?
                WHERE reservation_id = ?
                """,
                (as_utc_iso(current_time), reservation_id),
            )
            result = _reservation_view(
                _find_reservation(connection, reservation_id)
            )
            connection.commit()
            return result
        except Exception:
            connection.rollback()
            raise


def cancel_reservation(
    reservation_id: str,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    current_time = now or utc_now()
    with connect(path) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            expire_pending(connection, current_time)
            reservation = _find_reservation(connection, reservation_id)

            if reservation["status"] == "CANCELLED":
                connection.commit()
                return _reservation_view(reservation)
            if reservation["status"] != "PENDING":
                raise ConflictError(
                    f"Cannot cancel a {reservation['status']} reservation"
                )

            connection.execute(
                """
                UPDATE reservations
                SET status = 'CANCELLED', updated_at = ?
                WHERE reservation_id = ?
                """,
                (as_utc_iso(current_time), reservation_id),
            )
            result = _reservation_view(
                _find_reservation(connection, reservation_id)
            )
            connection.commit()
            return result
        except Exception:
            connection.rollback()
            raise

