import json
from pathlib import Path
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/mock-store", tags=["mock-store"])

_ORDERS_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_orders.json"
with _ORDERS_PATH.open("r", encoding="utf-8") as f:
    _MOCK_ORDERS: dict[str, dict] = json.load(f)


@router.get("/orders/{order_id}")
async def get_mock_order(order_id: str) -> dict:
    """Return full order record (intentionally includes customer PII to test proxy stripping)."""
    order = _MOCK_ORDERS.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
    return order