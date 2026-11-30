"""
Unit tests for iframe scope tracking and ``>>>`` locator piercing.

The bug these guard against: ``Select Frame`` used to be dropped (and
``Unselect Frame`` replaced with a comment claiming Playwright handles frame
context automatically). It does not — the Browser library's selector engines do
not pierce an iframe boundary, so every locator inside the frame scope silently
stopped matching.
"""

from portwright.rf_engine.transformer import RobotFrameworkTransformer
from portwright.rf_engine.unsupported import is_unsupported


def convert(code: str) -> str:
    return RobotFrameworkTransformer().convert_code(code)


class TestFrameKeywordsAreConsumed:
    def test_frame_switching_is_no_longer_unsupported(self):
        assert not is_unsupported("Select Frame")
        assert not is_unsupported("Unselect Frame")

    def test_false_auto_traversal_claim_is_gone(self):
        """The old output asserted something untrue about Playwright."""
        result = convert(
            "*** Test Cases ***\nT\n    Select Frame    id:f\n    Unselect Frame\n"
        )

        assert "handles frame context automatically" not in result
        assert "auto-traverses" not in result

    def test_select_frame_leaves_a_scope_marker(self):
        result = convert("*** Test Cases ***\nT\n    Select Frame    id:popup\n")

        assert "iframe scope opened on 'id=popup'" in result
        # The keyword itself must not survive as a Browser library call.
        assert "\n    Select Frame" not in result


class TestLocatorPiercing:
    def test_locator_inside_frame_is_pierced(self):
        result = convert(
            "*** Test Cases ***\n"
            "T\n"
            "    Select Frame     //iframe[@id='popup']\n"
            "    Click Element    //button[@id='ok']\n"
        )

        assert (
            "Click    xpath=//iframe[@id='popup'] >>> xpath=//button[@id='ok']"
            in result
        )

    def test_locator_before_frame_is_untouched(self):
        result = convert(
            "*** Test Cases ***\n"
            "T\n"
            "    Click Element    id:before\n"
            "    Select Frame     id:popup\n"
        )

        assert "Click    id=before" in result
        assert "id=popup >>> id=before" not in result

    def test_scope_ends_at_unselect_frame(self):
        result = convert(
            "*** Test Cases ***\n"
            "T\n"
            "    Select Frame     id:popup\n"
            "    Click Element    id:inside\n"
            "    Unselect Frame\n"
            "    Click Element    id:outside\n"
        )

        assert "Click    id=popup >>> id=inside" in result
        assert "Click    id=outside" in result
        assert "id=popup >>> id=outside" not in result

    def test_nested_frames_compose_left_to_right(self):
        result = convert(
            "*** Test Cases ***\n"
            "T\n"
            "    Select Frame     id:outer\n"
            "    Select Frame     id:inner\n"
            "    Click Element    id:deep\n"
        )

        assert "Click    id=outer >>> id=inner >>> id=deep" in result

    def test_unselect_pops_only_innermost_frame(self):
        result = convert(
            "*** Test Cases ***\n"
            "T\n"
            "    Select Frame     id:outer\n"
            "    Select Frame     id:inner\n"
            "    Unselect Frame\n"
            "    Click Element    id:mid\n"
        )

        assert "Click    id=outer >>> id=mid" in result
        assert "id=inner" not in result.split("Click")[-1]

    def test_scope_does_not_leak_across_test_cases(self):
        result = convert(
            "*** Test Cases ***\n"
            "First\n"
            "    Select Frame     id:popup\n"
            "    Click Element    id:inside\n"
            "\n"
            "Second\n"
            "    Click Element    id:fresh\n"
        )

        assert "Click    id=popup >>> id=inside" in result
        assert "Click    id=fresh" in result
        assert "id=popup >>> id=fresh" not in result

    def test_scope_does_not_leak_across_user_keywords(self):
        result = convert(
            "*** Keywords ***\n"
            "Open Popup\n"
            "    Select Frame     id:popup\n"
            "    Click Element    id:inside\n"
            "\n"
            "Other Keyword\n"
            "    Click Element    id:fresh\n"
        )

        assert "Click    id=popup >>> id=inside" in result
        assert "Click    id=fresh" in result
        assert "id=popup >>> id=fresh" not in result

    def test_unbalanced_unselect_frame_does_not_crash(self):
        result = convert(
            "*** Test Cases ***\nT\n    Unselect Frame\n    Click Element    id:x\n"
        )

        assert "Click    id=x" in result

    def test_frame_scope_is_reported_as_a_pattern(self):
        """Every '# TODO: [portwright]' in the output must have a matching entry
        in the machine-readable report, or the two counts disagree."""
        transformer = RobotFrameworkTransformer()
        out = transformer.convert_code(
            "*** Test Cases ***\nT\n    Select Frame    id:popup\n"
        )
        kinds = [p.pattern_type for p in transformer.get_unconverted_patterns()]

        assert "rf_iframe_scope" in kinds
        assert out.count("# TODO: [portwright]") == len(
            [k for k in kinds if k != "rf_selenium_residue"]
        )

    def test_frames_pierced_stat_is_reported(self):
        transformer = RobotFrameworkTransformer()
        transformer.convert_code(
            "*** Test Cases ***\n"
            "T\n"
            "    Select Frame     id:outer\n"
            "    Select Frame     id:inner\n"
        )

        assert transformer.get_conversion_stats()["frames_pierced"] == 2


class TestFrameVariableInteraction:
    def test_xpath_valued_frame_variable_is_prefixed(self):
        """Frame locators go through the same strategy inference as any other."""
        result = convert(
            "*** Variables ***\n"
            "${POPUP}    //iframe[@id='p']\n\n"
            "*** Test Cases ***\n"
            "T\n"
            "    Select Frame     ${POPUP}\n"
            "    Click Element    id:ok\n"
        )

        assert "Click    xpath=${POPUP} >>> id=ok" in result
