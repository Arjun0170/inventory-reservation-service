from fastapi.testclient import TestClient

from app.main import app


def test_complete_api_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("INVENTORY_DB_PATH", str(tmp_path / "api.db"))

    with TestClient(app) as client:
        create = client.post(
            "/products",
            json={
                "sku": "API-SKU",
                "name": "API Product",
                "initial_stock": 5,
            },
        )
        assert create.status_code == 201

        reserve = client.post(
            "/reservations",
            json={
                "request_id": "api-request-1",
                "sku": "API-SKU",
                "quantity": 4,
                "hold_minutes": 15,
            },
        )
        assert reserve.status_code == 201
        reservation_id = reserve.json()["reservation_id"]

        oversell = client.post(
            "/reservations",
            json={
                "request_id": "api-request-2",
                "sku": "API-SKU",
                "quantity": 2,
                "hold_minutes": 15,
            },
        )
        assert oversell.status_code == 409
        assert "Only 1 unit" in oversell.json()["detail"]

        confirm = client.post(f"/reservations/{reservation_id}/confirm")
        assert confirm.status_code == 200
        assert confirm.json()["status"] == "CONFIRMED"

        product = client.get("/products/API-SKU")
        assert product.json()["total_stock"] == 1
        assert product.json()["available_stock"] == 1


def test_validation_rejects_bad_input(tmp_path, monkeypatch):
    monkeypatch.setenv("INVENTORY_DB_PATH", str(tmp_path / "validation.db"))

    with TestClient(app) as client:
        response = client.post(
            "/products",
            json={
                "sku": "bad sku with spaces",
                "name": "",
                "initial_stock": -1,
            },
        )
        assert response.status_code == 422

