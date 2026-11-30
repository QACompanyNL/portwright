"""Mappings reviewed against SeleniumLibrary (docs/rf-mapping-review.md): the
parts the browser-paired probe does not reach."""

from pathlib import Path

import pytest

from portwright.pipeline.converter import ConversionPipeline
from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(body: str, keywords: str = "") -> tuple[str, list[str]]:
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(
        "*** Settings ***\nLibrary    SeleniumLibrary\n\n*** Test Cases ***\nT\n"
        f"{body}\n{keywords}"
    )
    types = [p.pattern_type for p in transformer.get_unconverted_patterns()]
    types += ["unsupported_keyword" for _ in transformer.get_unsupported_keywords()]
    return out.split("T\n", 1)[1], types


def test_page_text_checks_note_frames_in_a_file_that_selects_them() -> None:
    out, types = convert(
        "    Select Frame    id:f\n    Unselect Frame\n    Page Should Contain    Hi"
    )
    assert "searched this text in frames too" in out
    assert "rf_frame_text" in types
    _, types = convert("    Page Should Contain    Hi")
    assert "rf_frame_text" not in types


def test_page_text_is_searched_as_seleniumlibrary_does() -> None:
    out, types = convert('    Page Should Not Contain    it\'s "x"')
    assert (
        "Get Element Count    xpath=/html[contains(., concat('it', \"'\", 's \"x\"'))]"
        "    ==    0" in out
    )
    assert not types


def test_press_keys_on_an_element_clicks_first() -> None:
    out, _ = convert("    Press Keys    id:a    x")
    assert "    Click    id=a\n    Keyboard Key    press    x" in out


def test_press_keys_where_one_call_fits_is_flagged() -> None:
    _, types = convert("    Run Keyword And Ignore Error    Press Keys    id:a    x")
    assert types == ["rf_selenium_residue"]
    _, types = convert("    [Teardown]    Press Keys    id:a    x")
    assert types == ["rf_selenium_residue"]
    # without an element there is no click: one call
    out, types = convert("    Run Keyword And Ignore Error    Press Keys    None    x")
    assert "Keyboard Key    press    x" in out
    assert not types


def test_switch_browser_is_unsupported() -> None:
    out, types = convert("    Switch Browser    2")
    assert types == ["unsupported_keyword"]
    assert "Switch Browser" in out


def test_close_all_browsers_closes_every_browser() -> None:
    out, _ = convert("    Close All Browsers")
    assert "    Close Browser    ALL" in out


def test_no_presence_or_strict_mode_advisory_where_none_applies() -> None:
    _, types = convert(
        "    Wait Until Page Contains    Done\n    Page Should Contain Element    css:p"
    )
    assert "rf_element_state_depth" not in types
    assert "rf_strict_mode_risk" not in types


def test_frames_selected_in_a_shared_keyword_count_with_the_project(
    tmp_path: Path,
) -> None:
    (tmp_path / "frames.resource").write_text(
        "*** Keywords ***\nInto Frame\n    Select Frame    id:f\n", encoding="utf-8"
    )
    test = tmp_path / "t.robot"
    test.write_text(
        "*** Settings ***\nLibrary    SeleniumLibrary\nResource    frames.resource\n"
        "*** Test Cases ***\nT\n    Into Frame\n    Page Should Not Contain    Hi\n",
        encoding="utf-8",
    )
    code = test.read_text(encoding="utf-8")
    with_project = ConversionPipeline(project_root=tmp_path).convert(
        code, file_path=test
    )
    alone = ConversionPipeline().convert(code, file_path=test)
    assert "rf_frame_text" in [
        p.pattern_type for p in with_project.unconverted_patterns
    ]
    assert "rf_frame_text" not in [p.pattern_type for p in alone.unconverted_patterns]
