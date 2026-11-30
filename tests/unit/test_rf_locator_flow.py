"""Locators written away from the call: rewritten where only a locator reads
them, open where they may be text, and read across the project when given."""

from pathlib import Path

import pytest

from portwright.pipeline.converter import ConversionPipeline
from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit

HEAD = "*** Settings ***\nLibrary    SeleniumLibrary\n"


def convert(code: str) -> tuple[str, list[str]]:
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(HEAD + code)
    return out, [p.pattern_type for p in transformer.get_unconverted_patterns()]


def test_a_variable_used_only_as_a_locator_is_rewritten() -> None:
    out, types = convert(
        "*** Variables ***\n${L}    name:q\n*** Keywords ***\nK\n    Click Element    ${L}\n"
    )
    assert '${L}    [name="q"]' in out
    assert "Click    ${L}" in out
    assert not types


def test_a_variable_also_used_as_text_is_open() -> None:
    out, types = convert(
        "*** Variables ***\n${L}    id:q\n*** Keywords ***\nK\n"
        "    Click Element    ${L}\n    Log    ${L}\n"
    )
    assert "${L}    id:q" in out
    assert "also used as text in this file" in out
    assert types == ["rf_unsupported_locator"]


def test_text_that_does_not_name_a_strategy_is_left_alone() -> None:
    out, types = convert("*** Variables ***\n${T}    Note: call back\n")
    assert "${T}    Note: call back" in out
    assert not types


def test_the_locator_of_an_unsupported_keyword_counts() -> None:
    """Input Password is commented out; whoever rewrites it needs a Browser locator."""
    out, _ = convert(
        "*** Variables ***\n${P}    id:pw\n*** Keywords ***\nK\n    Input Password    ${P}    x\n"
    )
    assert "${P}    id=pw" in out


def test_a_nested_call_uses_the_variable_as_a_locator() -> None:
    out, types = convert(
        "*** Keywords ***\nK\n    ${l}=    Set Variable    id:a\n"
        "    Run Keyword And Return Status    Element Should Be Visible    ${l}\n"
    )
    assert "Set Variable    id=a" in out
    assert "Get Element States    ${l}" in out
    assert not types


def test_a_literal_reaches_a_locator_through_two_keywords() -> None:
    out, types = convert(
        "*** Test Cases ***\nT\n    Outer    id:a\n    Outer    send\n"
        "*** Keywords ***\nOuter\n    [Arguments]    ${x}\n    Inner    ${x}\n"
        "Inner\n    [Arguments]    ${y}\n    Click Element    ${y}\n"
    )
    assert "Outer    id=a" in out
    # a literal without a strategy is matched as SeleniumLibrary does
    assert "Outer    xpath=//*[(@id='send' or @name='send')]" in out
    assert not types


def test_a_locator_like_literal_to_an_argument_used_as_text_is_open() -> None:
    out, types = convert(
        "*** Test Cases ***\nT\n    Greet    name:Ann\n"
        "*** Keywords ***\nGreet\n    [Arguments]    ${who}\n    Log    ${who}\n"
    )
    assert "Greet    name:Ann" in out
    assert types == ["rf_unsupported_locator"]


def test_standard_library_keywords_are_not_the_suite_s() -> None:
    out, types = convert("*** Test Cases ***\nT\n    Should Be Equal    ${x}    id:5\n")
    assert "Should Be Equal    ${x}    id:5" in out
    assert not types


def test_lists_dictionaries_and_defaults() -> None:
    out, types = convert(
        "*** Variables ***\n@{L}    id:a    css:b\n&{D}    k=xpath://c\n"
        "*** Keywords ***\nK\n    [Arguments]    ${loc}=link:Save\n"
        "    Click Element    ${L}[1]\n    Click Element    ${D.k}\n    Click Element    ${loc}\n"
    )
    assert "@{L}    id=a    css=b" in out
    assert "&{D}    k=xpath=//c" in out
    assert '[Arguments]    ${loc}=css=a:text-is("Save")' in out
    assert not types


class TestProject:
    @pytest.fixture
    def project(self, tmp_path: Path) -> Path:
        (tmp_path / "locators.resource").write_text(
            "*** Variables ***\n${BTN}    id:go\n${OLD}    css:.gone\n",
            encoding="utf-8",
        )
        (tmp_path / "t.robot").write_text(
            HEAD + "Resource    locators.resource\n*** Test Cases ***\nT\n"
            "    Click Element    ${BTN}\n",
            encoding="utf-8",
        )
        return tmp_path

    def _resource(self, project: Path, root: Path | None) -> tuple[str, list[str]]:
        path = project / "locators.resource"
        result = ConversionPipeline(project_root=root).convert(
            path.read_text(encoding="utf-8"), file_path=path
        )
        return result.code, [p.pattern_type for p in result.unconverted_patterns]

    def test_a_locator_used_in_another_file_is_rewritten(self, project: Path) -> None:
        code, types = self._resource(project, project)
        assert "${BTN}    id=go" in code
        # nothing in the project reads it: it stays as written, without a TODO
        assert "${OLD}    css:.gone" in code
        assert not types

    def test_without_the_project_it_is_open(self, project: Path) -> None:
        code, types = self._resource(project, None)
        assert "${BTN}    id:go" in code
        assert types == ["rf_unsupported_locator", "rf_unsupported_locator"]

    def test_the_using_file_passes_the_variable_on_as_it_is(
        self, project: Path
    ) -> None:
        path = project / "t.robot"
        result = ConversionPipeline(project_root=project).convert(
            path.read_text(encoding="utf-8"), file_path=path
        )
        assert "Click    ${BTN}" in result.code


def test_files_already_converted_are_not_read_as_the_project(tmp_path: Path) -> None:
    from portwright.rf_engine.locator_flow import project_models

    (tmp_path / "t.robot").write_text(HEAD + "*** Test Cases ***\nT\n    Log    x\n")
    (tmp_path / "t_playwright.robot").write_text(
        "*** Settings ***\nLibrary    Browser\n*** Test Cases ***\nT\n    Click    ${BTN}\n"
    )
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "x.robot").write_text(HEAD)
    assert len(project_models(tmp_path)) == 1


def test_a_list_read_by_a_for_loop_is_not_left_silent(tmp_path: Path) -> None:
    (tmp_path / "t.robot").write_text(
        HEAD + "*** Variables ***\n@{F}    id:a\n*** Test Cases ***\nT\n"
        "    FOR    ${f}    IN    @{F}\n        Click Element    ${f}\n    END\n"
    )
    path = tmp_path / "t.robot"
    result = ConversionPipeline(project_root=tmp_path).convert(
        path.read_text(), file_path=path
    )
    assert [p.pattern_type for p in result.unconverted_patterns] == [
        "rf_unsupported_locator"
    ]
