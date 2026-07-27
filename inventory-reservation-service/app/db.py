import os
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "inventory.db"


def db_path() -> Path:
    return Path(os.getenv("INVENTORY_DB_PATH", DEFAULT_DB_PATH))


def connect(path: Path | None = None) -> sqlite3.Connection:
    connection = sqlite3.connect(
        path or db_path(),
        timeout=5,
        isolation_level=None,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def init_db(path: Path | None = None) -> None:
    with connect(path) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                sku TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                total_stock INTEGER NOT NULL CHECK (total_stock >= 0),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reservations (
                reservation_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                sku TEXT NOT NULL REFERENCES products(sku),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                status TEXT NOT NULL CHECK (
                    status IN ('PENDING', 'CONFIRMED', 'CANCELLED', 'EXPIRED')
                ),
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_reservations_sku_status
                ON reservations(sku, status);
            CREATE INDEX IF NOT EXISTS idx_reservations_expiry
                ON reservations(status, expires_at);
            """
        )

