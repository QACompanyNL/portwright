"""Location Should Be / Contain convert to Browser Get Url assertions (were TODOs:
a converted suite silently stopped checking where the browser is)."""

import pytest

from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(code: str) -> tuple[str, RobotFrameworkTransformer]:
    transformer = RobotFrameworkTransformer()
    return transformer.convert_code(code), transformer


def test_location_should_be_and_contain_become_get_url_assertions() -> None:
    out, t = convert(
        "*** Test Cases ***\nT\n    Location Should Be    ${WELCOME URL}\n"
        "    Location Should Contain    /orders    not on orders\n"
    )
    assert "    Get Url    ==    ${WELCOME URL}\n" in out
    assert "    Get Url    *=    /orders    message=not on orders\n" in out
    assert "TODO" not in out
    assert t.get_unsupported_keywords() == []
