"""A call RF resolves to the suite's own keyword is never converted as the
SeleniumLibrary keyword of the same name.

Found on the WebDemo suite: its resource defines ``Input Password``, and the
converter replaced every call with a TODO for SeleniumLibrary's (then unsupported)
``Input Password``, so the converted login never entered a password.
"""

from pathlib import Path

import pytest

from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(
    code: str, source: Path | None = None
) -> tuple[str, RobotFrameworkTransformer]:
    transformer = RobotFrameworkTransformer()
    return transformer.convert_code(code, source_path=source), transformer


SAME_FILE = """*** Settings ***
Library    SeleniumLibrary

*** Test Cases ***
Valid Login
    Input Password    mode
    Wait Until Keyword Succeeds    3x    1s    Input Password    mode
    SeleniumLibrary.Input Text    id:user    demo

*** Keywords ***
Input Password
    [Arguments]    ${password}
    Input Text    password_field    ${password}
"""


def test_a_keyword_defined_in_the_same_file_is_called_as_written() -> None:
    out, t = convert(SAME_FILE)
    # The calls keep calling the suite's keyword, also nested in a meta keyword
    assert "\n    Input Password    mode\n" in out
    assert "Wait Until Keyword Succeeds    3x    1s    Input Password    mode" in out
    assert "TODO" not in out
    assert t.get_unsupported_keywords() == []
    assert t.get_unconverted_patterns() == []
    # Library calls still convert: inside the keyword, and with an explicit prefix
    assert (
        "Fill Text    xpath=//*[(@id='password_field' or @name='password_field')]    ${password}"
        in out
    )
    assert "Fill Text    id=user    demo" in out


def test_an_explicit_library_prefix_still_means_the_library() -> None:
    code = SAME_FILE.replace(
        "    Input Password    mode\n    Wait",
        "    SeleniumLibrary.Input Password    id:pw    mode\n    Wait",
    )
    out, _ = convert(code)
    assert "Fill Text    id=pw    mode" in out


def test_a_keyword_from_an_imported_resource_shadows_the_library(
    tmp_path: Path,
) -> None:
    (tmp_path / "resource.robot").write_text(
        "*** Keywords ***\nInput Password\n    [Arguments]    ${p}\n    Input Text    pw    ${p}\n"
    )
    suite = tmp_path / "login.robot"
    code = (
        "*** Settings ***\nLibrary    SeleniumLibrary\nResource    resource.robot\n\n"
        "*** Test Cases ***\nLogin\n    [Setup]    Input Password    x\n    input_password    mode\n"
    )
    suite.write_text(code)
    out, t = convert(code, source=suite)
    # Case and underscores do not matter to RF, nor to the match; fixtures too
    assert "    input_password    mode\n" in out
    assert "[Setup]    Input Password    x" in out
    assert "TODO" not in out
    assert t.get_unconverted_patterns() == []

    # Without the import the same call is SeleniumLibrary's again
    alone = (
        "*** Settings ***\nLibrary    SeleniumLibrary\n\n"
        "*** Test Cases ***\nLogin\n    Input Password    id:pw    mode\n"
    )
    out_alone, _ = convert(alone)
    assert "Fill Text    id=pw    mode" in out_alone


def test_an_embedded_argument_keyword_shadows_a_library_name() -> None:
    code = (
        "*** Test Cases ***\nT\n    Close Browser\n\n"
        "*** Keywords ***\nClose ${what}\n    Log    closing ${what}\n"
    )
    out, _ = convert(code)
    assert "\n    Close Browser\n" in out
    assert "Close Context" not in out and "Close Page" not in out


def test_without_a_user_keyword_nothing_changes() -> None:
    out, t = convert(
        "*** Test Cases ***\nT\n    Input Text    id:user    demo\n    Input Password    id:pw    secret\n"
    )
    assert "Fill Text    id=user    demo" in out
    assert "Fill Text    id=pw    secret" in out
    assert t.get_unsupported_keywords() == []


class _NewApi:
    """RF 7.3 and later: ``matches()`` returns a bool."""

    def __init__(self, result: bool) -> None:
        self.result = result

    def matches(self, name: str) -> bool:
        return self.result


class _OldApi:
    """RF 7.0 to 7.2: only ``match()``, which returns a match object or None."""

    def __init__(self, result: object | None) -> None:
        self.result = result

    def match(self, name: str) -> object | None:
        return self.result


def test_embedded_matching_works_on_the_old_and_new_rf_api() -> None:
    # On RF < 7.3 calling matches() crashed every conversion of a suite with an
    # embedded-argument keyword; CI only ran the newest RF, so nothing caught it
    from portwright.rf_engine.user_keywords import embedded_matches

    assert embedded_matches(_NewApi(True), "Select Team Ajax")
    assert not embedded_matches(_NewApi(False), "Select Team Ajax")
    assert embedded_matches(_OldApi(object()), "Select Team Ajax")
    assert not embedded_matches(_OldApi(None), "Select Team Ajax")
