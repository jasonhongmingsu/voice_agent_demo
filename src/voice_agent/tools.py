from __future__ import annotations

import json
from copy import deepcopy
from typing import Annotated, Any, Literal

from agents import RunContextWrapper, function_tool
from pydantic import BaseModel, Field

from voice_agent.context import AppContext


ToolProfile = Literal["company", "optimized"]


class OptionInput(BaseModel):
    name: str | None = Field(default=None, description="Combo or modifier name")
    quantity: int | None = Field(default=None, ge=1, description="Combo or modifier quantity")


class CartItemInput(BaseModel):
    dishName: str = Field(description="Dish name exactly as shown on the menu")
    dishId: int = Field(description="Numeric dish ID shown in square brackets on the menu")
    sizeName: str | None = Field(default=None, description="Selected size, when the dish has sizes")
    quantity: int = Field(ge=1, description="Quantity of this dish")
    comboSelections: list[OptionInput] | None = Field(
        default=None,
        description="All confirmed combo or modifier selections for this dish",
    )


COMPANY_DESCRIPTIONS = {
    "add_or_update_cart_by_id": (
        "You must call this tool immediately after the customer indicates that they have "
        "completed their order and have no other dishes to order. Before calling it, ensure "
        "all dishes ordered by the customer have been added to the shopping cart."
    ),
    "add_multiple_items": (
        "List of information for all dishes. Each dish contains dishName, dishId, sizeName, "
        "quantity, and comboSelections (all combo selections of each dish)."
    ),
    "add_or_update_cart": (
        "You must call this tool immediately after the customer completes ordering a dish, "
        "after all combo options are confirmed or if no combo options exist. This tool updates "
        "the cart with the complete dish details. Do not skip this step."
    ),
    "place_order": (
        "You must call this tool immediately after the customer indicates that they have "
        "completed their order and have no other dishes to order. Before calling it, ensure "
        "all dishes ordered by the customer have been added to the shopping cart."
    ),
}


OPTIMIZED_DESCRIPTIONS = {
    "add_or_update_cart_by_id": (
        "Update an item that is already in the cart after the customer changes its quantity, "
        "size, or options. Use the menu dishId to identify the item. Do not use this tool to "
        "place the final order."
    ),
    "add_multiple_items": (
        "Add two or more fully specified dishes from one customer turn in a single call. Every "
        "item must contain the exact menu dishName and dishId, quantity, and all confirmed "
        "size or combo selections."
    ),
    "add_or_update_cart": (
        "Add one fully specified dish to the cart immediately after its required options are "
        "confirmed. Use the exact menu dishName and dishId. Do not wait until the end of the order."
    ),
    "place_order": (
        "Place the pickup order only after the customer explicitly says they are finished and "
        "the cart already contains every requested dish. Pass an empty orderNotes list when the "
        "customer has no notes. Never use this tool to add or update a dish."
    ),
}

SAMPLE_CART_ITEM = {
    "orderType": "pickup",
    "dishName": "Example Dish",
    "dishId": 1001,
    "sizeName": None,
    "quantity": 1,
    "options": [],
}

SAMPLE_CART_ARGUMENT = {
    "dishName": "Example Dish",
    "dishId": 1001,
    "sizeName": None,
    "quantity": 1,
    "comboSelections": [],
}

SCHEMA_REJECTION_EXAMPLE = {
    "executed": False,
    "reason": "参数不符合工具 JSON Schema，调用不会进入 Mock 后端",
}

TOOL_OUTPUT_EXAMPLES = {
    "add_or_update_cart_by_id": {
        "success": {
            "ok": True,
            "mockMode": "observation_only",
            "action": "updated",
            "sourceTool": "add_or_update_cart_by_id",
            "receivedArguments": {
                "orderType": "pickup",
                "dishName": "Example Dish",
                "dishId": 1001,
                "sizeName": None,
                "quantity": 1,
                "options": [],
            },
            "item": SAMPLE_CART_ITEM,
            "cart": [SAMPLE_CART_ITEM],
        },
        "failure": SCHEMA_REJECTION_EXAMPLE,
    },
    "add_multiple_items": {
        "success": {
            "ok": True,
            "mockMode": "observation_only",
            "receivedArguments": {
                "orderType": "pickup",
                "itemList": [SAMPLE_CART_ARGUMENT],
            },
            "addedItems": [SAMPLE_CART_ITEM],
            "cart": [SAMPLE_CART_ITEM],
        },
        "failure": SCHEMA_REJECTION_EXAMPLE,
    },
    "add_or_update_cart": {
        "success": {
            "ok": True,
            "mockMode": "observation_only",
            "action": "added",
            "sourceTool": "add_or_update_cart",
            "receivedArguments": {
                "orderType": "pickup",
                "dishName": "Example Dish",
                "dishId": 1001,
                "sizeName": None,
                "quantity": 1,
                "options": [],
            },
            "item": SAMPLE_CART_ITEM,
            "cart": [SAMPLE_CART_ITEM],
        },
        "failure": SCHEMA_REJECTION_EXAMPLE,
    },
    "place_order": {
        "success": {
            "ok": True,
            "mockMode": "observation_only",
            "receivedArguments": {
                "orderType": "pickup",
                "orderNotes": [],
            },
            "order": {
                "orderId": "MOCK-0001",
                "orderType": "pickup",
                "orderNotes": [],
                "items": [SAMPLE_CART_ITEM],
                "status": "placed",
            },
        },
        "failure": SCHEMA_REJECTION_EXAMPLE,
    },
}


def _result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _options(value: list[OptionInput] | None) -> list[dict[str, Any]] | None:
    if value is None:
        return None
    return [option.model_dump() for option in value]


def _add_or_update_cart_by_id(
    context: RunContextWrapper[AppContext],
    orderType: Annotated[str, Field(description="Delivery method for the order, normally pickup")],
    dishName: Annotated[str, Field(description="Dish name exactly as shown on the menu")],
    dishId: Annotated[int, Field(description="Numeric dish ID from the menu")],
    quantity: Annotated[int, Field(ge=1, description="Quantity of this dish")],
    sizeName: Annotated[str | None, Field(description="Selected size, if applicable")] = None,
    options: Annotated[
        list[OptionInput] | None,
        Field(description="All confirmed combo or modifier selections"),
    ] = None,
) -> str:
    result = context.context.backend.add_or_update_cart(
        order_type=orderType,
        dish_name=dishName,
        dish_id=dishId,
        quantity=quantity,
        size_name=sizeName,
        options=_options(options),
        source_tool="add_or_update_cart_by_id",
    )
    context.context.event_log.record(
        "mock_tool_executed",
        tool="add_or_update_cart_by_id",
        arguments={
            "orderType": orderType,
            "dishName": dishName,
            "dishId": dishId,
            "sizeName": sizeName,
            "quantity": quantity,
            "options": _options(options),
        },
        result=result,
    )
    return _result(result)


def _add_or_update_cart(
    context: RunContextWrapper[AppContext],
    orderType: Annotated[str, Field(description="Delivery method for the order, normally pickup")],
    dishName: Annotated[str, Field(description="Dish name exactly as shown on the menu")],
    dishId: Annotated[int, Field(description="Numeric dish ID from the menu")],
    quantity: Annotated[int, Field(ge=1, description="Quantity of this dish")],
    sizeName: Annotated[str | None, Field(description="Selected size, if applicable")] = None,
    options: Annotated[
        list[OptionInput] | None,
        Field(description="All confirmed combo or modifier selections"),
    ] = None,
) -> str:
    result = context.context.backend.add_or_update_cart(
        order_type=orderType,
        dish_name=dishName,
        dish_id=dishId,
        quantity=quantity,
        size_name=sizeName,
        options=_options(options),
        source_tool="add_or_update_cart",
    )
    context.context.event_log.record(
        "mock_tool_executed",
        tool="add_or_update_cart",
        arguments={
            "orderType": orderType,
            "dishName": dishName,
            "dishId": dishId,
            "sizeName": sizeName,
            "quantity": quantity,
            "options": _options(options),
        },
        result=result,
    )
    return _result(result)


def _add_multiple_items(
    context: RunContextWrapper[AppContext],
    orderType: Annotated[str, Field(description="Delivery method for the order, normally pickup")],
    itemList: Annotated[
        list[CartItemInput] | None,
        Field(description="List of fully specified dishes to add"),
    ] = None,
) -> str:
    items = [item.model_dump() for item in itemList] if itemList else None
    result = context.context.backend.add_multiple_items(
        order_type=orderType,
        item_list=items,
    )
    context.context.event_log.record(
        "mock_tool_executed",
        tool="add_multiple_items",
        arguments={"orderType": orderType, "itemList": items},
        result=result,
    )
    return _result(result)


def _place_order(
    context: RunContextWrapper[AppContext],
    orderType: Annotated[str, Field(description="Delivery method for the order, normally pickup")],
    orderNotes: Annotated[
        list[str],
        Field(description="Order-level notes such as allergies; use an empty list for no notes"),
    ],
) -> str:
    result = context.context.backend.place_order(
        order_type=orderType,
        order_notes=orderNotes,
    )
    context.context.event_log.record(
        "mock_tool_executed",
        tool="place_order",
        arguments={"orderType": orderType, "orderNotes": orderNotes},
        result=result,
    )
    return _result(result)


def build_voice_tools(profile: ToolProfile):
    descriptions = COMPANY_DESCRIPTIONS if profile == "company" else OPTIMIZED_DESCRIPTIONS
    strict_mode = profile == "optimized"
    return [
        function_tool(
            name_override="add_or_update_cart_by_id",
            description_override=descriptions["add_or_update_cart_by_id"],
            use_docstring_info=False,
            strict_mode=strict_mode,
        )(_add_or_update_cart_by_id),
        function_tool(
            name_override="add_multiple_items",
            description_override=descriptions["add_multiple_items"],
            use_docstring_info=False,
            strict_mode=strict_mode,
        )(_add_multiple_items),
        function_tool(
            name_override="add_or_update_cart",
            description_override=descriptions["add_or_update_cart"],
            use_docstring_info=False,
            strict_mode=strict_mode,
        )(_add_or_update_cart),
        function_tool(
            name_override="place_order",
            description_override=descriptions["place_order"],
            use_docstring_info=False,
            strict_mode=strict_mode,
            needs_approval=True,
        )(_place_order),
    ]


def _schema_type(schema: dict[str, Any]) -> str:
    if "$ref" in schema:
        return str(schema["$ref"]).rsplit("/", 1)[-1]
    if "anyOf" in schema:
        return " | ".join(_schema_type(item) for item in schema["anyOf"])
    schema_type = schema.get("type", "unknown")
    if schema_type == "array":
        return f"array<{_schema_type(schema.get('items', {}))}>"
    return str(schema_type)


def _parameter_catalog(schema: dict[str, Any]) -> list[dict[str, Any]]:
    required = set(schema.get("required", []))
    parameters: list[dict[str, Any]] = []
    for name, definition in schema.get("properties", {}).items():
        variants = definition.get("anyOf", [])
        parameters.append(
            {
                "name": name,
                "type": _schema_type(definition),
                "required": name in required,
                "nullable": any(item.get("type") == "null" for item in variants),
                "description": definition.get("description", ""),
                "minimum": definition.get("minimum"),
                "maximum": definition.get("maximum"),
            }
        )
    return parameters


def get_tool_catalog(profile: ToolProfile) -> dict[str, Any]:
    """Return the exact input schemas sent to the model plus Mock output examples."""

    if profile not in {"company", "optimized"}:
        raise ValueError("工具配置只能是 company 或 optimized")

    catalog = []
    for tool in build_voice_tools(profile):
        catalog.append(
            {
                "name": tool.name,
                "description": tool.description,
                "strict": tool.strict_json_schema,
                "needs_approval": bool(tool.needs_approval),
                "parameters": _parameter_catalog(tool.params_json_schema),
                "input_schema": deepcopy(tool.params_json_schema),
                "output_format": "JSON string",
                "output_examples": deepcopy(TOOL_OUTPUT_EXAMPLES[tool.name]),
            }
        )
    return {"profile": profile, "count": len(catalog), "tools": catalog}
