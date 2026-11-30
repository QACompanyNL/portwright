"""
Regression tests for the Robot Framework residue detector.

Found via a stress test against SeleniumLibrary's own atest suite (80
files, adversarial — exercises all 186 keywords): ~230 SL-keyword lines
passed through the main transformer silently, in four shapes — a keyword
name buried in a BuiltIn meta-keyword's arguments, a test/keyword-level
[Setup]/[Teardown]/[Template] fixture (never visited by the main pass at
all), a custom library import alias, and a case-mismatched call. This is
the safety net: a final pass over the fully converted tree that flags any
surviving SeleniumLibrary keyword name instead of letting it pass through
silently — mirroring the Python AST engine's residue detector.
"""

import pytest

from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(code: str) -> str:
    transformer = RobotFrameworkTransformer()
    return transformer.convert_code(code)


def convert_with_patterns(code: str):
    transformer = RobotFrameworkTransformer()
    result = transformer.convert_code(code)
    return result, transformer.get_unconverted_patterns()


class TestMetaKeywordArguments:
    """Bare nested keywords inside BuiltIn meta-keywords are now *converted*,
    not merely flagged — the bare form is how these are usually written, and
    flagging left the reader to do a mechanical conversion by hand."""

    def test_bare_nested_keyword_in_run_keyword_and_expect_error_converted(self):
        code = """*** Test Cases ***
Test
    Run Keyword And Expect Error    *    Click Element    id:foo
"""
        out = convert(code)
        assert "Run Keyword And Expect Error    *    Click    id=foo" in out
        assert "TODO: [portwright]" not in out

    def test_bare_nested_keyword_in_wait_until_keyword_succeeds_converted(self):
        code = """*** Test Cases ***
Test
    Wait Until Keyword Succeeds    5s    1s    Click Element    id:foo
"""
        out = convert(code)
        assert "Wait Until Keyword Succeeds    5s    1s    Click    id=foo" in out
        assert "TODO: [portwright]" not in out

    def test_nested_keyword_args_are_also_transformed(self):
        """Everything after the nested name belongs to it, so its locator and
        argument transformations must be applied too."""
        code = """*** Test Cases ***
Test
    Wait Until Keyword Succeeds    5x    2s    Wait Until Element Is Visible    id:msg    10
"""
        out = convert(code)
        assert "Wait For Elements State    id=msg    visible    timeout=10s" in out

    def test_unconvertible_nested_keyword_still_flagged(self):
        """An unsupported keyword has no Browser-library equivalent to convert
        to, so it must still be reported rather than silently passed through."""
        code = """*** Test Cases ***
Test
    Run Keyword And Ignore Error    Mouse Down    id:up
"""
        out, patterns = convert_with_patterns(code)
        residue = [p for p in patterns if p.pattern_type == "rf_selenium_residue"]
        assert len(residue) == 1
        assert "TODO: [portwright]" in out

    def test_prefixed_nested_keyword_converted_including_its_locator(self):
        """The prefixed form used to have only its *name* replaced, leaving the
        SeleniumLibrary-style locator behind."""
        code = """*** Test Cases ***
Test
    Run Keyword And Expect Error    *    SeleniumLibrary.Click Element    id:foo
"""
        out = convert(code)
        assert "Run Keyword And Expect Error    *    Click    id=foo" in out
        assert "TODO: [portwright]" not in out

    def test_unrelated_meta_keyword_args_untouched(self):
        code = """*** Test Cases ***
Test
    Run Keyword And Expect Error    ValueError: *    My Custom Keyword    arg1
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out


class TestFixtureAutoConversion:
    """[Setup]/[Teardown] at the test/keyword level are distinct AST node
    types from the settings-table Test/Suite Setup/Teardown, but both are
    now fully converted (name, locator, transform_args) by
    `RobotFrameworkTransformer._convert_fixture_keyword` — no TODO needed
    for an ordinary mapped keyword."""

    def test_teardown_keyword_converted_with_locator(self):
        code = """*** Test Cases ***
Test
    Click Element    id:foo
    [Teardown]    Click Element    id:foo
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out
        assert "[Teardown]    Click    id=foo" in out

    def test_setup_keyword_converted_with_locator(self):
        code = """*** Test Cases ***
Test
    [Setup]    Click Element    id:foo
    No Operation
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out
        assert "[Setup]    Click    id=foo" in out

    def test_teardown_requiring_manual_review_gets_todo_and_converts(self):
        code = """*** Test Cases ***
Test
    No Operation
    [Teardown]    Execute JavaScript    return 1
"""
        out = convert(code)
        assert "TODO: Manually verify this converted keyword" in out
        assert "[Teardown]    Evaluate JavaScript    ${None}    () => 1" in out

    def test_teardown_needing_several_calls_is_flagged(self):
        """A teardown holds one call; List Selection Should Be needs four."""
        code = """*** Test Cases ***
Test
    No Operation
    [Teardown]    List Selection Should Be    id:sel    a    b
"""
        out = convert(code)
        assert "TODO: [portwright]" in out
        assert "[Teardown]    List Selection Should Be    id:sel    a    b" in out


class TestTemplateAlwaysFlagged:
    """[Template]'s own arguments live in the test body's data rows, not
    the statement itself — the transformer has no hook to convert those,
    so a known SeleniumLibrary keyword here is always flagged, never
    auto-converted."""

    def test_template_flagged(self):
        code = """*** Test Cases ***
Test
    [Template]    Click Element
    id:foo
"""
        out = convert(code)
        assert "TODO: [portwright]" in out
        assert "[Template]    Click Element" in out


class TestFixtureGapsStillFlagged:
    """Even with full conversion for [Setup]/[Teardown], unsupported
    keywords and "Open Browser" can't be safely handled there (see
    `_convert_fixture_keyword`'s docstring) — they should still be
    flagged, not silently left broken or dropped."""

    def test_unsupported_keyword_in_teardown_flagged(self):
        code = """*** Test Cases ***
Test
    No Operation
    [Teardown]    Mouse Down    id:upload
"""
        out = convert(code)
        assert "TODO: [portwright]" in out
        assert "[Teardown]    Mouse Down    id:upload" in out

    def test_open_browser_in_setup_flagged(self):
        code = """*** Test Cases ***
Test
    [Setup]    Open Browser    https://example.com    chrome
    No Operation
"""
        out = convert(code)
        assert "TODO: [portwright]" in out

    def test_unrelated_teardown_untouched(self):
        code = """*** Test Cases ***
Test
    No Operation
    [Teardown]    My Custom Cleanup Keyword
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out


class TestPartiallyHandledSettingsFixtures:
    """Suite/Test Setup/Teardown are fully converted by the main pass
    (name, locator, transform_args — same logic as [Setup]/[Teardown]) —
    the residue detector should only flag what that conversion genuinely
    can't handle: unsupported keywords and "Open Browser"."""

    def test_unsupported_keyword_as_suite_teardown_flagged(self):
        """Real gap found via stress-test revalidation: the fixture
        converter only checks KEYWORD_MAPPINGS, never the unsupported
        list, so an unsupported keyword used as a Suite Teardown passed
        through completely untouched."""
        code = """*** Settings ***
Suite Teardown    Set Selenium Timeout    5 seconds

*** Test Cases ***
Test
    No Operation
"""
        out = convert(code)
        assert "TODO: [portwright]" in out

    def test_open_browser_as_suite_setup_flagged(self):
        """ "Open Browser" expands to two keywords in the main body, which
        doesn't fit in a single fixture statement, so the fixture
        converter deliberately leaves it untouched — it isn't a
        KEYWORD_MAPPINGS entry."""
        code = """*** Settings ***
Suite Setup    Open Browser    https://example.com    chrome

*** Test Cases ***
Test
    No Operation
"""
        out = convert(code)
        assert "TODO: [portwright]" in out

    def test_suite_teardown_with_locator_converted(self):
        code = """*** Settings ***
Test Teardown    Click Element    id:foo

*** Test Cases ***
Test
    No Operation
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out
        assert "Test Teardown    Click    id=foo" in out

    def test_correctly_mapped_suite_teardown_not_flagged(self):
        code = """*** Settings ***
Suite Teardown    Close All Browsers

*** Test Cases ***
Test
    No Operation
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out
        assert "Close Browser" in out


class TestCaseAndAliasMismatches:
    """Names are compared as Robot Framework does, so these convert."""

    def test_lowercase_keyword_call_converted(self):
        code = """*** Test Cases ***
Test
    click element    id:foo
    Click_Element    id:foo
"""
        out = convert(code)
        assert out.count("    Click    id=foo") == 2
        assert "TODO: [portwright]" not in out

    def test_custom_alias_prefixed_keyword_converted(self):
        code = """*** Settings ***
Library    SeleniumLibrary    AS    SL

*** Test Cases ***
Test
    SL.Click Element    id:foo
    SL.Select Frame    id:frame
    SL.Click Element    id:bar
"""
        out = convert(code)
        assert "    Click    id=foo" in out
        assert "    Click    id=frame >>> id=bar" in out

    def test_alias_of_another_library_untouched(self):
        code = """*** Test Cases ***
Test
    Other.Click Element    id:foo
"""
        assert "Other.Click Element    id:foo" in convert(code)

    def test_normal_case_keyword_not_flagged(self):
        code = """*** Test Cases ***
Test
    Click Element    id:foo
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out


class TestNoFalsePositives:
    def test_clean_conversion_has_no_residue_todo(self):
        code = """*** Settings ***
Library    SeleniumLibrary

*** Test Cases ***
Test
    Open Browser    https://example.com    chrome
    Click Element    id:foo
    Input Text    id:bar    hello
    Close Browser
"""
        out = convert(code)
        assert "TODO: [portwright]" not in out

    def test_clean_conversion_emits_no_residue_patterns(self):
        code = """*** Test Cases ***
Test
    Click Element    id:foo
"""
        _, patterns = convert_with_patterns(code)
        residue = [p for p in patterns if p.pattern_type == "rf_selenium_residue"]
        assert residue == []

    def test_ordinary_user_keyword_untouched(self):
        code = """*** Test Cases ***
Test
    My Custom Keyword    arg1    arg2
"""
        out = convert(code)
        assert "TODO" not in out
