from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import init_db  # noqa: E402
from app.errors import ConflictError  # noqa: E402
from app.service import create_product  # noqa: E402


PRODUCTS = [
    ("KEYBOARD-01", "Mechanical Keyboard", 20),
    ("MOUSE-01", "Wireless Mouse", 35),
    ("DOCK-01", "USB-C Dock", 12),
]


if __name__ == "__main__":
    init_db()
    for sku, name, stock in PRODUCTS:
        try:
            product = create_product(sku, name, stock)
            print(f"created {product['sku']}")
        except ConflictError:
            print(f"already exists: {sku}")

