from voice_agent.eval_tools import matches_expected, score_case


def test_nested_expected_subset_matching() -> None:
    expected = {
        "orderType": "pickup",
        "itemList": [{"dishId": 827, "quantity": 1}],
    }
    actual = {
        "orderType": "Pickup",
        "itemList": [{"dishId": 827, "quantity": 1, "sizeName": None}],
        "extra": "allowed",
    }

    assert matches_expected(expected, actual)


def test_score_rejects_extra_tool_call() -> None:
    case = {
        "expected_calls": [
            {"name": "add_or_update_cart", "arguments": {"dishId": 828}}
        ]
    }
    actual = [
        {"name": "add_or_update_cart", "arguments": {"dishId": 828}},
        {"name": "place_order", "arguments": {}},
    ]

    score = score_case(case, actual)

    assert score["passed"] is False

