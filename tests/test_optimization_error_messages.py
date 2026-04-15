# tests/test_optimization_error_messages.py
from app.models.enums import OptimizationErrorCode
from app.services.optimization_error_messages import get_error_message


def test_every_error_code_has_a_message():
    for code in OptimizationErrorCode:
        msg = get_error_message(code, {})
        assert msg.title
        assert msg.description
        assert msg.severity in ("error", "warning")


def test_tier_cap_message_interpolates_details():
    msg = get_error_message(
        OptimizationErrorCode.TIER_CAP_EXCEEDED,
        {"tier_slug": "pro", "max_allowed": 3, "requested": 5},
    )
    assert "3" in msg.description
    assert "pro" in msg.description.lower()
