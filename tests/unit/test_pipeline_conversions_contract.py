"""
Regression tests for `ConversionResult.conversions` — the authoritative
"how many things did this actually convert" count used by the CLI's
`conversions:` stdout line.

Found via the stdout-contract audit: the RF engine's raw stats dict
includes an `unsupported_keywords` counter alongside the real conversion
counters, so `sum(ast_stats.values())` (what the CLI used to compute)
double-counted unsupported keywords as successful conversions. A file
with zero real conversions and two unsupported keywords reported
`conversions: 2`. The Python engine's stats dict has no such counter, so
it never had this bug — this is a real cross-engine contract mismatch,
not a hypothetical one.
"""

from pathlib import Path

import pytest

from portwright.pipeline.converter import ConversionPipeline

pytestmark = pytest.mark.unit


class TestRFConversionsExcludesUnsupported:
    def test_unsupported_only_file_reports_zero_conversions(self):
        src = """*** Test Cases ***
Test
    Mouse Down    id:upload
    Handle Alert
"""
        pipeline = ConversionPipeline()
        result = pipeline.convert(src, file_path=Path("test.robot"))

        assert result.conversions == 0
        assert len(result.unconverted_patterns) == 2
        # the raw stat is still tracked for --verbose/report purposes
        assert result.ast_stats is not None
        assert result.ast_stats["unsupported_keywords"] == 2

    def test_mixed_file_conversions_excludes_unsupported_count(self):
        src = """*** Test Cases ***
Test
    Click Element    id:foo
    Mouse Down    id:upload
"""
        pipeline = ConversionPipeline()
        result = pipeline.convert(src, file_path=Path("test.robot"))

        # 1 real keyword conversion + 1 locator conversion, NOT +1 for the
        # unsupported "Mouse Down"
        assert result.conversions == result.ast_stats["keywords_converted"] + (
            result.ast_stats["locators_converted"]
            + result.ast_stats["library_imports_converted"]
            + result.ast_stats["browser_management_split"]
        )
        assert "unsupported_keywords" not in str(result.conversions)


class TestPythonConversionsMatchesRawSum:
    """Python's stats dict has no non-conversion counters, so `conversions`
    should still equal the plain sum — this pins the existing behavior so a
    future refactor can't silently change it."""

    def test_conversions_equals_sum_of_ast_stats(self):
        src = 'driver.get("https://example.com")\ndriver.find_element("id", "x")'
        pipeline = ConversionPipeline()
        result = pipeline.convert(src, file_path=Path("test.py"))

        assert result.conversions == sum(result.ast_stats.values())


class TestReportMatchesStdoutConversions:
    """The markdown report's total must agree with the `conversions:` stdout
    line — it used to sum the raw RF stats, counting unsupported keywords."""

    def test_rf_report_excludes_unsupported_keywords(self, tmp_path):
        from portwright.reporting import append_file_result

        src = """*** Test Cases ***
Test
    Click Element    id:foo
    Mouse Down    id:upload
    Handle Alert
"""
        result = ConversionPipeline().convert(src, file_path=Path("test.robot"))
        report = tmp_path / "report.md"
        append_file_result(
            report,
            Path("test.robot"),
            result.ast_stats,
            result.unconverted_patterns,
            result.conversions,
        )

        text = report.read_text(encoding="utf-8")
        assert f"**Conversions:** {result.conversions}" in text
        assert "unsupported_keywords:" not in text
        assert "**Unconverted patterns:** 2" in text
