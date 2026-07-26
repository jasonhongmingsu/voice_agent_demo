from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4


MENU_LINE = re.compile(r"^\[(?P<id>\d+)\]\s+(?P<name>.+?)(?:\s+\(|\s+--|$)")


def parse_menu_text(text: str) -> dict[int, str]:
    menu: dict[int, str] = {}
    for raw_line in text.splitlines():
        match = MENU_LINE.match(raw_line.strip())
        if match:
            menu[int(match.group("id"))] = match.group("name").strip()
    return menu


def parse_menu(prompt_path: Path) -> dict[int, str]:
    menu = parse_menu_text(prompt_path.read_text(encoding="utf-8"))
    if not menu:
        raise ValueError(f"没有从提示词中解析到 [dishId] 菜名：{prompt_path}")
    return menu


def parse_menu_json(text: str, *, source: str = "Mock 菜单 JSON") -> dict[int, str]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{source} 不是合法 JSON：{exc}") from exc

    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not items:
        raise ValueError(f"{source} 必须包含非空 items 数组")

    menu: dict[int, str] = {}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"{source} 的 items[{index}] 必须是对象")
        dish_id = item.get("dishId")
        dish_name = item.get("dishName")
        if isinstance(dish_id, bool) or not isinstance(dish_id, int) or dish_id <= 0:
            raise ValueError(f"{source} 的 items[{index}].dishId 必须是正整数")
        if not isinstance(dish_name, str) or not dish_name.strip():
            raise ValueError(f"{source} 的 items[{index}].dishName 不能为空")
        if dish_id in menu:
            raise ValueError(f"{source} 包含重复 dishId：{dish_id}")
        menu[dish_id] = dish_name.strip()
    return menu


def _write_menu_file(path: Path, menu: dict[int, str]) -> None:
    payload = {
        "version": 1,
        "items": [
            {"dishId": dish_id, "dishName": dish_name}
            for dish_id, dish_name in sorted(menu.items())
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary_path.write_text(
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n",
            encoding="utf-8",
        )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def load_or_seed_menu(
    *,
    menu_path: Path,
    prompt_path: Path,
    fallback_path: Path,
    menu_seed_text: str = "",
    prompt_seed_text: str = "",
) -> dict[int, str]:
    """Load the independent Mock menu, seeding it once for backwards compatibility."""

    if menu_path.is_file():
        return parse_menu_json(
            menu_path.read_text(encoding="utf-8"),
            source=str(menu_path),
        )

    if menu_seed_text.strip():
        menu = parse_menu_json(menu_seed_text, source="MOCK_MENU_TEXT")
    else:
        prompt_menu = parse_menu_text(prompt_path.read_text(encoding="utf-8"))
        if prompt_menu:
            menu = prompt_menu
        else:
            original_prompt_menu = parse_menu_text(prompt_seed_text)
            if original_prompt_menu:
                menu = original_prompt_menu
            else:
                menu = parse_menu_json(
                    fallback_path.read_text(encoding="utf-8"),
                    source=str(fallback_path),
                )

    _write_menu_file(menu_path, menu)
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

    @classmethod
    def from_files(
        cls,
        *,
        menu_path: Path,
        prompt_path: Path,
        fallback_path: Path,
        menu_seed_text: str = "",
        prompt_seed_text: str = "",
    ) -> "RestaurantMockBackend":
        return cls(
            load_or_seed_menu(
                menu_path=menu_path,
                prompt_path=prompt_path,
                fallback_path=fallback_path,
                menu_seed_text=menu_seed_text,
                prompt_seed_text=prompt_seed_text,
            )
        )

    def instructions_menu_suffix(self, prompt: str) -> str:
        """Inject the tool menu only when the editable prompt does not contain it."""

        if all(f"[{dish_id}]" in prompt for dish_id in self.menu):
            return ""
        menu_lines = "\n".join(
            f"[{dish_id}] {dish_name}"
            for dish_id, dish_name in sorted(self.menu.items())
        )
        return (
            "\n\n# Mock tool menu (injected by the application)\n"
            "Use these exact dish IDs and dish names when calling cart tools.\n"
            f"{menu_lines}"
        )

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
