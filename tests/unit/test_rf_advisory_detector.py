"""
Unit tests for the advisory pass.

These findings are all judgement calls that depend on the page under test, so
the contract is: annotate, never rewrite. Each test therefore asserts both that
the advisory appears *and* that the converted keyword is untouched.
"""

import pytest

from portwright.rf_engine.advisory_detector import (
    _is_strict_mode_risky,
    _locator_name_mismatch,
    _targets_option_element,
)
from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(body: str) -> tuple[str, list[str]]:
    transformer = RobotFrameworkTransformer()
    code = f"*** Test Cases ***\nTest\n{body}"
    out = transformer.convert_code(code)
    kinds = [p.pattern_type for p in transformer.get_unconverted_patterns()]
    return out, kinds


class TestUnnecessarySleep:
    def test_sleep_is_flagged_but_kept(self):
        out, kinds = convert("    Sleep    2s\n")

        assert "rf_unnecessary_sleep" in kinds
        assert "Sleep    2s" in out

    def test_no_sleep_no_flag(self):
        _, kinds = convert("    Click Element    id:a\n")

        assert "rf_unnecessary_sleep" not in kinds


class TestRedundantWait:
    def test_visibility_wait_before_action_on_same_locator(self):
        out, kinds = convert(
            "    Wait Until Element Is Visible    id:submit\n"
            "    Click Element    id:submit\n"
        )

        # Kept and counted, not flagged: it is harmless and parity counts it
        assert "rf_redundant_wait" not in kinds
        assert "is likely redundant" not in out
        assert "Wait For Elements State    id=submit    visible" in out

    def test_wait_on_different_locator_is_not_flagged(self):
        _, kinds = convert(
            "    Wait Until Element Is Visible    id:spinner\n"
            "    Click Element    id:submit\n"
        )

        assert "rf_redundant_wait" not in kinds

    def test_wait_not_followed_by_action_is_not_flagged(self):
        _, kinds = convert("    Wait Until Element Is Visible    id:submit\n")

        assert "rf_redundant_wait" not in kinds


class TestAjaxRace:
    def test_read_immediately_after_select_is_flagged(self):
        _, kinds = convert(
            "    Select From List By Label    id:country    NL\n"
            "    Get Text    id:result\n"
        )

        assert "rf_ajax_race" in kinds

    def test_read_without_preceding_action_is_not_flagged(self):
        _, kinds = convert("    Get Text    id:result\n")

        assert "rf_ajax_race" not in kinds


class TestElementStateDepth:
    def test_attached_wait_is_flagged(self):
        _, kinds = convert("    Wait Until Page Contains Element    id:row\n")

        assert "rf_element_state_depth" in kinds

    def test_visible_wait_is_not_flagged(self):
        _, kinds = convert("    Wait Until Element Is Visible    id:row\n")

        assert "rf_element_state_depth" not in kinds


class TestOptionClick:
    def test_clicking_an_option_is_flagged(self):
        _, kinds = convert(
            "    Click Element    //select[@id='c']/option[@value='nl']\n"
        )

        assert "rf_option_click" in kinds

    @pytest.mark.parametrize(
        "locator",
        ["//select[@id='c']/option", "css=select#c option", "//option[@value='x']"],
    )
    def test_option_shapes_detected(self, locator):
        assert _targets_option_element(locator)

    @pytest.mark.parametrize("locator", ["//div[@id='options-panel']", "id=optional"])
    def test_option_substring_does_not_false_positive(self, locator):
        assert not _targets_option_element(locator)


class TestStrictModeRisk:
    @pytest.mark.parametrize(
        "locator",
        [
            "xpath=//tr",
            "xpath=//td",
            "xpath=//div[@class='grid-label']",
            "css=.btn",
        ],
    )
    def test_generic_locators_are_risky(self, locator):
        assert _is_strict_mode_risky(locator)

    @pytest.mark.parametrize(
        "locator",
        [
            "id=submit",
            "xpath=//div[@id='unique']",
            "xpath=(//tr)[1]",
            "xpath=//tr[last()]",
            "xpath=//input[@name='q']",
            "text=Sign in",
            # A variable's cardinality genuinely can't be judged statically.
            "xpath=${ROW}",
        ],
    )
    def test_specific_locators_are_not_risky(self, locator):
        assert not _is_strict_mode_risky(locator)

    def test_generic_locator_flagged_end_to_end(self):
        out, kinds = convert("    Click Element    //tr\n")

        assert "rf_strict_mode_risk" in kinds
        # Flagged, never auto-indexed — picking the wrong element silently
        # would change what the test asserts.
        assert "Click    xpath=//tr" in out
        assert "(//tr)[1]" not in out

    def test_frame_pierced_locator_judged_on_final_segment(self):
        """Only the segment after the last '>>>' identifies the target."""
        assert _is_strict_mode_risky("id=frame >>> xpath=//tr")
        assert not _is_strict_mode_risky("id=frame >>> xpath=//div[@id='x']")


class TestLocatorNameMismatch:
    """The one advisory that exists to *prevent* an edit.

    Strategy comes from the variable's value, so a Selenium-era name can end up
    contradicting a correct prefix. "Fixing" the prefix to match the name gives
    a locator that silently never matches.
    """

    @pytest.mark.parametrize(
        "locator,expected",
        [
            ("xpath=${CSS_BUTTON}", ("xpath", "css")),
            ("css=${XPATH_ROW}", ("css", "xpath")),
            ("xpath=${cssButton}", ("xpath", "css")),
            ("id=frame >>> xpath=${CSS_X}", ("xpath", "css")),
        ],
    )
    def test_mismatches_detected(self, locator, expected):
        assert _locator_name_mismatch(locator) == expected

    @pytest.mark.parametrize(
        "locator",
        [
            "xpath=${XPATH_ROW}",  # name agrees with prefix
            "css=${CSS_BUTTON}",
            "xpath=${ROW}",  # name claims no strategy
            "xpath=//div[@id='x']",  # not a variable reference
            "${LOC}",  # no prefix emitted
            "css=div.${CLS}",  # composed, not a whole-selector variable
        ],
    )
    def test_no_false_positives(self, locator):
        assert _locator_name_mismatch(locator) is None

    @pytest.mark.parametrize(
        "name", ["VALID_USER", "NAME_FIELD", "LINK_URL", "CLASS_A"]
    )
    def test_ambiguous_english_words_are_not_strategy_claims(self, name):
        # id/name/class/link are ordinary words in RF variable names; matching
        # them would swamp the check with false positives.
        assert _locator_name_mismatch(f"xpath=${{{name}}}") is None

    def test_flagged_end_to_end_without_rewriting(self):
        code = """*** Variables ***
${CSS_BUTTON}    //button[@type='submit']

*** Test Cases ***
Test
    Click Element    ${CSS_BUTTON}
"""
        transformer = RobotFrameworkTransformer()
        out = transformer.convert_code(code)
        kinds = [p.pattern_type for p in transformer.get_unconverted_patterns()]

        assert "rf_locator_name_mismatch" in kinds
        # The prefix must survive the advisory untouched — it is the correct one.
        assert "Click    xpath=${CSS_BUTTON}" in out

    def test_agreeing_name_is_not_flagged_end_to_end(self):
        code = """*** Variables ***
${XPATH_ROW}    //tr[@class='r']

*** Test Cases ***
Test
    Click Element    ${XPATH_ROW}
"""
        transformer = RobotFrameworkTransformer()
        out = transformer.convert_code(code)
        kinds = [p.pattern_type for p in transformer.get_unconverted_patterns()]

        assert "rf_locator_name_mismatch" not in kinds
        assert "Click    xpath=${XPATH_ROW}" in out


class TestAdvisoriesAreAnnotationOnly:
    def test_no_keyword_is_removed_or_rewritten(self):
        out, _ = convert(
            "    Sleep    1s\n"
            "    Wait Until Element Is Visible    id:a\n"
            "    Click Element    id:a\n"
        )

        assert "Sleep    1s" in out
        assert "Wait For Elements State    id=a    visible" in out
        assert "Click    id=a" in out

    def test_clean_code_gets_no_advisories(self):
        out, kinds = convert(
            "    Click Element    id:submit\n    Input Text    id:name    Bob\n"
        )

        assert kinds == []
        assert "TODO" not in out


class TestFixedSleepEverywhere:
    """A fixed sleep never re-checks the page: flagged wherever it is written.
    A retry loop (Wait Until Keyword Succeeds) is not a fixed sleep."""

    @pytest.mark.parametrize(
        "body",
        [
            "    BuiltIn.Sleep    2s",
            "    Run Keyword If    $x    Sleep    2s",
            "    Run Keywords    No Operation    AND    Sleep    2s",
            "    [Setup]    Sleep    2s\n    No Operation",
            "    No Operation\n    [Teardown]    Sleep    2s",
        ],
    )
    def test_flagged(self, body: str) -> None:
        _, kinds = convert(body)
        assert kinds.count("rf_unnecessary_sleep") == 1

    def test_a_retry_loop_is_not_a_sleep(self) -> None:
        _, kinds = convert(
            "    Wait Until Keyword Succeeds    3x    1s    No Operation"
        )
        assert "rf_unnecessary_sleep" not in kinds


def test_waits_before_an_action_are_counted_in_the_report(tmp_path) -> None:
    from portwright.pipeline.converter import ConversionPipeline
    from portwright.reporting.report_writer import append_file_result

    result = ConversionPipeline().convert(
        "*** Settings ***\nLibrary    SeleniumLibrary\n*** Test Cases ***\nT\n"
        "    Wait Until Element Is Visible    id:a\n    Click Element    id:a\n",
        file_path=tmp_path / "t.robot",
    )
    assert result.ast_stats["waits_before_action"] == 1
    counted = {k: v for k, v in result.ast_stats.items() if k != "waits_before_action"}
    assert result.conversions == sum(counted.values()) - counted["unsupported_keywords"]
    report = tmp_path / "r.md"
    append_file_result(
        report,
        tmp_path / "t.robot",
        result.ast_stats,
        result.unconverted_patterns,
        result.conversions,
    )
    assert "Waits before an action on the same element:** 1" in report.read_text()
