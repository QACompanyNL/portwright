"""Every call is converted or flagged, wherever it stands."""

import pytest
from robot.api import TestSuite as Suite
from robot.api import get_model
from robot.api.parsing import ModelVisitor

from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(body: str) -> tuple[str, list[str]]:
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(f"*** Test Cases ***\nT\n{body}\n")
    kinds = [p.pattern_type for p in transformer.get_unconverted_patterns()]
    assert not syntax_errors(out), out
    return out, kinds


def syntax_errors(code: str) -> list[str]:
    errors: list[str] = []

    class Collector(ModelVisitor):
        def generic_visit(self, node):
            errors.extend(getattr(node, "errors", ()))
            super().generic_visit(node)

    Collector().visit(get_model(code))
    return errors


@pytest.mark.parametrize("block", ["TRY", "EXCEPT", "FINALLY", "WHILE", "GROUP"])
def test_unsupported_keyword_is_reported_in_every_block(block):
    call = "        Mouse Down    id:a\n        No Operation"
    body = {
        "TRY": f"    TRY\n{call}\n    EXCEPT\n        No Operation\n    END",
        "EXCEPT": f"    TRY\n        No Operation\n    EXCEPT\n{call}\n    END",
        "FINALLY": f"    TRY\n        No Operation\n    FINALLY\n{call}\n    END",
        "WHILE": f"    WHILE    True\n{call}\n    END",
        "GROUP": f"    GROUP    g\n{call}\n    END",
    }[block]
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(f"*** Test Cases ***\nT\n{body}\n")
    assert len(transformer.get_unsupported_keywords()) == 1
    assert "        # TODO: Manual conversion required" in out


def test_frame_scope_reaches_into_try():
    out, _ = convert(
        "    Select Frame    id:f\n    TRY\n        Click Element    id:a\n"
        "    FINALLY\n        Unselect Frame\n    END\n    Click Element    id:b"
    )
    assert "Click    id=f >>> id=a" in out
    assert "    Click    id=b" in out
    assert "    FINALLY\n        # portwright: end of iframe scope" in out
    assert "        No Operation\n    END" in out


def test_block_emptied_by_an_unsupported_step_does_not_start_to_pass():
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(
        "*** Test Cases ***\nT\n    TRY\n        Mouse Down    id:a\n"
        "    EXCEPT\n        Log    x\n    END\n"
    )
    assert syntax_errors(out) == ["TRY branch cannot be empty."]


def test_inline_if_with_assign_keeps_the_assignment_in_every_branch():
    out, _ = convert(
        "    ${v}=    IF    $x    Get Value    id:a    ELSE IF    $y    Get Text    id:b"
        "    ELSE    Get Text    id:c"
    )
    assert "        ${v}=    Get Property    id=a    value\n" in out
    assert "    ELSE IF    $y\n        ${v}=    Get Text    id=b\n" in out
    assert "    ELSE\n        ${v}=    Get Text    id=c\n    END" in out


def test_inline_if_with_assign_and_no_else_still_assigns_none():
    out, _ = convert("    ${v}=    IF    $x    Get Text    id:a")
    assert "    ELSE\n        ${v}=    Set Variable    ${None}\n    END" in out


def test_inline_if_that_needs_two_calls():
    out, _ = convert(
        "    IF    $x    Open Browser    u    chrome    ELSE    Reload Page"
    )
    assert "        New Page    u\n    ELSE\n        Reload\n    END" in out


def test_inline_if_with_return():
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(
        "*** Keywords ***\nK\n    IF    $x    RETURN    ELSE    Click Element    id:a\n"
    )
    assert (
        "    IF    $x\n        RETURN\n    ELSE\n        Click    id=a\n    END" in out
    )
    assert not syntax_errors(out)


@pytest.mark.parametrize(
    "source, expected",
    [
        (
            "Run Keywords    Click Element    id:a    AND    Input Text    id:b    x",
            "Run Keywords    Click    id=a    AND    Fill Text    id=b    x",
        ),
        ("Run Keywords    Reload Page    Go Back", "Run Keywords    Reload    Go Back"),
        (
            "Run Keyword If    $x    Click Element    id:a    ELSE IF    $y"
            "    Get Text    id:b    ELSE    Reload Page",
            "Run Keyword If    $x    Click    id=a    ELSE IF    $y"
            "    Get Text    id=b    ELSE    Reload",
        ),
        (
            "Wait Until Keyword Succeeds    3x    1s    Run Keyword And Ignore Error"
            "    Click Element    id:a",
            "Wait Until Keyword Succeeds    3x    1s    Run Keyword And Ignore Error"
            "    Click    id=a",
        ),
        (
            "BuiltIn.Run Keyword And Return    Get Text    id:a",
            "BuiltIn.Run Keyword And Return    Get Text    id=a",
        ),
        (
            "My Retry    3    SeleniumLibrary.Click Element    id:a",
            "My Retry    3    Click    id=a",
        ),
        # an argument that reads like a keyword is not a call
        (
            "Run Keyword And Expect Error    Click Element    My Keyword    Reload Page",
            "Run Keyword And Expect Error    Click Element    My Keyword    Reload Page",
        ),
    ],
)
def test_nested_calls(source, expected):
    out, kinds = convert(f"    {source}")
    assert f"    {expected}\n" in out
    assert "rf_selenium_residue" not in kinds


def test_nested_call_that_cannot_be_converted_is_flagged_once_and_kept():
    out, kinds = convert(
        "    Run Keywords    Open Browser    u    chrome    AND    Click Element    id:a"
    )
    assert kinds.count("rf_selenium_residue") == 1
    assert "Run Keywords    Open Browser    u    chrome    AND    Click    id=a" in out


def test_fixture_with_run_keywords():
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(
        "*** Settings ***\n"
        "Test Setup    Run Keywords    Go To    u    AND    Click Element    id:a\n"
        "Test Teardown    Run Keyword If Test Failed    Mouse Down    id:a\n"
    )
    assert "Test Setup    Run Keywords    Go To    u    AND    Click    id=a" in out
    assert "# TODO: [portwright] Unconverted SeleniumLibrary reference" in out
    assert len(transformer.get_unconverted_patterns()) == 1


def test_converted_call_with_the_same_name_is_not_flagged():
    _, kinds = convert("    Close Browser\n    Run Keyword    Get Title")
    assert kinds == []


def test_suite_keyword_wins_in_nested_calls():
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(
        "*** Test Cases ***\nT\n    Run Keyword    Click Element    id:a\n"
        "*** Keywords ***\nclick_element\n    [Arguments]    ${l}\n    Log    ${l}\n"
    )
    assert "Run Keyword    Click Element    id:a" in out


def test_output_is_a_runnable_suite():
    out, _ = convert(
        "    TRY\n        Click Element    id:a\n    EXCEPT\n        Reload Page\n    END"
    )
    assert Suite.from_string(out).tests[0].body
