from __future__ import annotations

import re
from copy import deepcopy
from pathlib import Path
from threading import Lock
from typing import Any


MENU_LINE = re.compile(r"^\[(?P<id>\d+)\]\s+(?P<name>.+?)(?:\s+\(|\s+--|$)")


def parse_menu(prompt_path: Path) -> dict[int, str]:
    menu: dict[int, str] = {}
    for raw_line in prompt_path.read_text(encoding="utf-8").splitlines():
        match = MENU_LINE.match(raw_line.strip())
        if match:
            menu[int(match.group("id"))] = match.group("name").strip()
    if not menu:
        raise ValueError(f"没有从提示词中解析到 [dishId] 菜名：{prompt_path}")
    return menu


class RestaurantMockBackend:
    """In-memory restaurant cart used to validate tool selection and arguments."""

    def __init__(self, menu: dict[int, str]) -> None:
        self.menu = dict(menu)
        self._cart: dict[int, dict[str, Any]] = {}
        self._orders: list[dict[str, Any]] = []
        self._lock = Lock()

    @classmethod
    def from_prompt(cls, prompt_path: Path) -> "RestaurantMockBackend":
        return cls(parse_menu(prompt_path))

    @staticmethod
    def _normalize_options(options: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        if not options:
            return []
        return [
            {
                "name": str(option.get("name") or "").strip(),
                "quantity": int(option.get("quantity") or 1),
            }
            for option in options
        ]

    def _validate_item(
        self,
        *,
        dish_name: str,
        dish_id: int,
        quantity: int,
    ) -> dict[str, Any] | None:
        expected_name = self.menu.get(dish_id)
        if expected_name is None:
            return {"ok": False, "reason": "dishId 不在菜单中", "dishId": dish_id}
        if dish_id == 1093:
            return {"ok": False, "reason": "该菜品已售罄", "dishId": dish_id}
        if expected_name.casefold() != dish_name.strip().casefold():
            return {
                "ok": False,
                "reason": "dishName 与 dishId 不匹配",
                "dishId": dish_id,
                "expectedDishName": expected_name,
                "receivedDishName": dish_name,
            }
        if quantity < 1:
            return {"ok": False, "reason": "quantity 必须大于等于 1"}
        return None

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
        validation_error = self._validate_item(
            dish_name=dish_name,
            dish_id=dish_id,
            quantity=quantity,
        )
        if validation_error:
            return validation_error
        if order_type.strip().lower() != "pickup":
            return {"ok": False, "reason": "本 Mock 餐厅仅支持 pickup"}

        item = {
            "orderType": "pickup",
            "dishName": self.menu[dish_id],
            "dishId": dish_id,
            "sizeName": size_name.strip() if size_name else None,
            "quantity": quantity,
            "options": self._normalize_options(options),
        }
        with self._lock:
            action = "updated" if dish_id in self._cart else "added"
            self._cart[dish_id] = item
        return {
            "ok": True,
            "action": action,
            "sourceTool": source_tool,
            "item": deepcopy(item),
            "cart": self.cart,
        }

    def add_multiple_items(
        self,
        *,
        order_type: str,
        item_list: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        if not item_list:
            return {"ok": False, "reason": "itemList 不能为空"}

        for item in item_list:
            validation_error = self._validate_item(
                dish_name=str(item.get("dishName") or ""),
                dish_id=int(item.get("dishId") or 0),
                quantity=int(item.get("quantity") or 0),
            )
            if validation_error:
                return validation_error
        if order_type.strip().lower() != "pickup":
            return {"ok": False, "reason": "本 Mock 餐厅仅支持 pickup"}

        results = []
        for item in item_list:
            result = self.add_or_update_cart(
                order_type=order_type,
                dish_name=str(item["dishName"]),
                dish_id=int(item["dishId"]),
                quantity=int(item["quantity"]),
                size_name=item.get("sizeName"),
                options=item.get("comboSelections"),
                source_tool="add_multiple_items",
            )
            results.append(result["item"])
        return {"ok": True, "addedItems": results, "cart": self.cart}

    def place_order(self, *, order_type: str, order_notes: list[str]) -> dict[str, Any]:
        if order_type.strip().lower() != "pickup":
            return {"ok": False, "reason": "本 Mock 餐厅仅支持 pickup"}
        with self._lock:
            if not self._cart:
                return {"ok": False, "reason": "购物车为空，不能下单"}
            order = {
                "orderId": f"MOCK-{len(self._orders) + 1:04d}",
                "orderType": "pickup",
                "orderNotes": list(order_notes),
                "items": deepcopy(list(self._cart.values())),
                "status": "placed",
            }
            self._orders.append(order)
            self._cart.clear()
        return {"ok": True, "order": deepcopy(order)}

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

