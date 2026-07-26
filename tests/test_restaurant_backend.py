from pathlib import Path

from voice_agent.restaurant_backend import (
    RestaurantMockBackend,
    load_or_seed_menu,
    parse_menu,
)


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


def test_menu_is_seeded_once_then_independent_from_prompt(tmp_path: Path) -> None:
    prompt = tmp_path / "prompt.txt"
    menu_path = tmp_path / "mock_menu.json"
    fallback = tmp_path / "fallback.json"
    prompt.write_text(PROMPT, encoding="utf-8")
    fallback.write_text(
        '{"items":[{"dishId":999,"dishName":"Fallback Dish"}]}',
        encoding="utf-8",
    )

    seeded = load_or_seed_menu(
        menu_path=menu_path,
        prompt_path=prompt,
        fallback_path=fallback,
    )
    prompt.write_text("A new prompt without menu lines.", encoding="utf-8")
    reloaded = load_or_seed_menu(
        menu_path=menu_path,
        prompt_path=prompt,
        fallback_path=fallback,
    )

    assert seeded == reloaded
    assert reloaded[827] == "Edamame"


def test_prompt_without_menu_uses_fallback_and_receives_injected_menu(
    tmp_path: Path,
) -> None:
    prompt = tmp_path / "prompt.txt"
    menu_path = tmp_path / "mock_menu.json"
    fallback = tmp_path / "fallback.json"
    prompt_text = "You are a concise ordering assistant."
    prompt.write_text(prompt_text, encoding="utf-8")
    fallback.write_text(
        '{"items":[{"dishId":999,"dishName":"Fallback Dish"}]}',
        encoding="utf-8",
    )

    backend = RestaurantMockBackend.from_files(
        menu_path=menu_path,
        prompt_path=prompt,
        fallback_path=fallback,
    )
    suffix = backend.instructions_menu_suffix(prompt_text)

    assert backend.menu == {999: "Fallback Dish"}
    assert "[999] Fallback Dish" in suffix


def test_original_cloud_prompt_can_recover_menu_after_saved_prompt_changed(
    tmp_path: Path,
) -> None:
    prompt = tmp_path / "prompt.txt"
    menu_path = tmp_path / "mock_menu.json"
    fallback = tmp_path / "fallback.json"
    prompt.write_text("A saved prompt without menu lines.", encoding="utf-8")
    fallback.write_text(
        '{"items":[{"dishId":999,"dishName":"Fallback Dish"}]}',
        encoding="utf-8",
    )

    menu = load_or_seed_menu(
        menu_path=menu_path,
        prompt_path=prompt,
        fallback_path=fallback,
        prompt_seed_text=PROMPT,
    )

    assert menu[827] == "Edamame"
    assert 999 not in menu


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
