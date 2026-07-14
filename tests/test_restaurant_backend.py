from pathlib import Path

from voice_agent.restaurant_backend import RestaurantMockBackend, parse_menu


PROMPT = """
# Menu
[827] Edamame ($5.99)
[828] Popcorn Chicken ($9.99)
[1093] Shanghai Vegetable Bun(3 pcs) -- SOLD OUT
"""


def _backend(tmp_path: Path) -> RestaurantMockBackend:
    prompt = tmp_path / "prompt.txt"
    prompt.write_text(PROMPT, encoding="utf-8")
    return RestaurantMockBackend.from_prompt(prompt)


def test_parse_menu(tmp_path: Path) -> None:
    prompt = tmp_path / "prompt.txt"
    prompt.write_text(PROMPT, encoding="utf-8")

    menu = parse_menu(prompt)

    assert menu[827] == "Edamame"
    assert menu[1093] == "Shanghai Vegetable Bun(3 pcs)"


def test_add_and_update_cart(tmp_path: Path) -> None:
    backend = _backend(tmp_path)

    added = backend.add_or_update_cart(
        order_type="pickup",
        dish_name="Popcorn Chicken",
        dish_id=828,
        quantity=1,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart",
    )
    updated = backend.add_or_update_cart(
        order_type="pickup",
        dish_name="Popcorn Chicken",
        dish_id=828,
        quantity=3,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart_by_id",
    )

    assert added["action"] == "added"
    assert updated["action"] == "updated"
    assert backend.cart[0]["quantity"] == 3


def test_sold_out_item_is_rejected(tmp_path: Path) -> None:
    backend = _backend(tmp_path)

    result = backend.add_or_update_cart(
        order_type="pickup",
        dish_name="Shanghai Vegetable Bun(3 pcs)",
        dish_id=1093,
        quantity=1,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart",
    )

    assert result["ok"] is False
    assert backend.cart == []


def test_place_order_requires_cart_then_clears_it(tmp_path: Path) -> None:
    backend = _backend(tmp_path)
    assert backend.place_order(order_type="pickup", order_notes=[])["ok"] is False
    backend.add_or_update_cart(
        order_type="pickup",
        dish_name="Edamame",
        dish_id=827,
        quantity=1,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart",
    )

    result = backend.place_order(order_type="pickup", order_notes=[])

    assert result["ok"] is True
    assert result["order"]["orderId"] == "MOCK-0001"
    assert backend.cart == []

