from voice_agent.restaurant_backend import RestaurantMockBackend


def test_mock_accepts_arguments_without_menu_validation() -> None:
    backend = RestaurantMockBackend()

    result = backend.add_or_update_cart(
        order_type="delivery",
        dish_name="Any name produced by the model",
        dish_id=999999,
        quantity=2,
        size_name="Large",
        options=[{"name": "Extra spicy", "quantity": 1}],
        source_tool="add_or_update_cart",
    )

    assert result["ok"] is True
    assert result["mockMode"] == "observation_only"
    assert result["receivedArguments"]["dishId"] == 999999
    assert result["receivedArguments"]["orderType"] == "delivery"
    assert result["item"] == {
        "orderType": "delivery",
        "dishName": "Any name produced by the model",
        "dishId": 999999,
        "sizeName": "Large",
        "quantity": 2,
        "options": [{"name": "Extra spicy", "quantity": 1}],
    }


def test_mock_updates_same_dish_id_without_judging_name() -> None:
    backend = RestaurantMockBackend()
    backend.add_or_update_cart(
        order_type="pickup",
        dish_name="First model value",
        dish_id=828,
        quantity=1,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart",
    )

    updated = backend.add_or_update_cart(
        order_type="anything",
        dish_name="Changed model value",
        dish_id=828,
        quantity=3,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart_by_id",
    )

    assert updated["action"] == "updated"
    assert backend.cart[0]["dishName"] == "Changed model value"
    assert backend.cart[0]["quantity"] == 3


def test_sold_out_id_is_not_special_cased() -> None:
    backend = RestaurantMockBackend()

    result = backend.add_or_update_cart(
        order_type="pickup",
        dish_name="Whatever the prompt says",
        dish_id=1093,
        quantity=1,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart",
    )

    assert result["ok"] is True
    assert result["item"]["dishId"] == 1093


def test_empty_multiple_items_call_is_recordable() -> None:
    backend = RestaurantMockBackend()

    result = backend.add_multiple_items(order_type="unknown", item_list=None)

    assert result["ok"] is True
    assert result["addedItems"] == []
    assert result["cart"] == []


def test_place_order_accepts_empty_cart_for_manual_review() -> None:
    backend = RestaurantMockBackend()

    result = backend.place_order(order_type="delivery", order_notes=[])

    assert result["ok"] is True
    assert result["mockMode"] == "observation_only"
    assert result["order"]["orderType"] == "delivery"
    assert result["order"]["items"] == []


def test_place_order_captures_and_clears_cart() -> None:
    backend = RestaurantMockBackend()
    backend.add_or_update_cart(
        order_type="pickup",
        dish_name="Edamame",
        dish_id=827,
        quantity=1,
        size_name=None,
        options=None,
        source_tool="add_or_update_cart",
    )

    result = backend.place_order(order_type="pickup", order_notes=["No utensils"])

    assert result["ok"] is True
    assert result["order"]["orderId"] == "MOCK-0001"
    assert result["order"]["items"][0]["dishId"] == 827
    assert backend.cart == []
