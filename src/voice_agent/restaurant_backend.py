from __future__ import annotations

from copy import deepcopy
from threading import Lock
from typing import Any


class RestaurantMockBackend:
    """In-memory tool stub that records calls without judging business correctness."""

    def __init__(self) -> None:
        self._cart: dict[int, dict[str, Any]] = {}
        self._orders: list[dict[str, Any]] = []
        self._lock = Lock()

    def add_or_update_cart(
        self,
        *,
        order_type: str,
        dish_name: str,
        dish_id: int,
        quantity: int,
        size_name: str | None,
        options: list[dict[str, Any]] | None,
        source_tool: str,
    ) -> dict[str, Any]:
        item = {
            "orderType": order_type,
            "dishName": dish_name,
            "dishId": dish_id,
            "sizeName": size_name,
            "quantity": quantity,
            "options": deepcopy(options) if options is not None else [],
        }
        with self._lock:
            action = "updated" if dish_id in self._cart else "added"
            self._cart[dish_id] = item
        return {
            "ok": True,
            "mockMode": "observation_only",
            "action": action,
            "sourceTool": source_tool,
            "receivedArguments": {
                "orderType": order_type,
                "dishName": dish_name,
                "dishId": dish_id,
                "sizeName": size_name,
                "quantity": quantity,
                "options": deepcopy(options),
            },
            "item": deepcopy(item),
            "cart": self.cart,
        }

    def add_multiple_items(
        self,
        *,
        order_type: str,
        item_list: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        results = []
        for item in item_list or []:
            result = self.add_or_update_cart(
                order_type=order_type,
                dish_name=str(item.get("dishName") or ""),
                dish_id=int(item.get("dishId") or 0),
                quantity=int(item.get("quantity") or 0),
                size_name=item.get("sizeName"),
                options=item.get("comboSelections"),
                source_tool="add_multiple_items",
            )
            results.append(result["item"])
        return {
            "ok": True,
            "mockMode": "observation_only",
            "receivedArguments": {
                "orderType": order_type,
                "itemList": deepcopy(item_list),
            },
            "addedItems": results,
            "cart": self.cart,
        }

    def place_order(self, *, order_type: str, order_notes: list[str]) -> dict[str, Any]:
        with self._lock:
            order = {
                "orderId": f"MOCK-{len(self._orders) + 1:04d}",
                "orderType": order_type,
                "orderNotes": list(order_notes),
                "items": deepcopy(list(self._cart.values())),
                "status": "placed",
            }
            self._orders.append(order)
            self._cart.clear()
        return {
            "ok": True,
            "mockMode": "observation_only",
            "receivedArguments": {
                "orderType": order_type,
                "orderNotes": list(order_notes),
            },
            "order": deepcopy(order),
        }

    @property
    def cart(self) -> list[dict[str, Any]]:
        return deepcopy(list(self._cart.values()))

    @property
    def orders(self) -> list[dict[str, Any]]:
        return deepcopy(self._orders)

    def historical_order_text(self) -> str:
        if not self._orders:
            return "No historical orders in this mock session."
        return str(self._orders[-1])
