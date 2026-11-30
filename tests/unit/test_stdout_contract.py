"""
Golden-output conformance suite for spec/stdout-contract.md.

Every rule in the spec has a corresponding assertion here, run against
real output from both engines (not mocked strings) — this is what lets a
future third engine (JS/TS) be verified against the same bar without
reading either existing engine's source.
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from portwright.cli.main import app

pytestmark = pytest.mark.unit

runner = CliRunner()

KNOWN_PATTERN_TYPES = {
    "unsupported_keyword",
    "rf_unsupported_argument",
    "rf_unsupported_locator",
    "rf_selenium_residue",
    "unsupported_pattern",
    "selenium_residue",
    "select_property",
    "select_deselect",
    "webdriverwait_condition",
    "execute_script",
    # Advisory family — converted successfully, but Playwright's execution
    # model may make it behave differently from Selenium.
    "rf_strict_mode_risk",
    "rf_element_state_depth",
    "rf_unnecessary_sleep",
    "rf_redundant_wait",
    "rf_ajax_race",
    "rf_option_click",
    "rf_iframe_scope",
    "rf_frame_text",
}

# Pattern types where `fix` is documented as always-specific guidance
# (never the generic catch-all text) — see spec's "Pattern types" table.
CATCH_ALL_PATTERN_TYPES = {"selenium_residue", "rf_selenium_residue"}


def parse_contract_lines(stdout: str) -> list[tuple[str, str]]:
    """Parse stdout per the spec's own rule: split each line on the first
    `": "` only. Returns an ordered list of (key, value) pairs, preserving
    duplicates (pattern groups repeat keys)."""
    pairs = []
    for line in stdout.splitlines():
        if ": " not in line:
            continue
        key, _, value = line.partition(": ")
        pairs.append((key, value))
    return pairs


def group_into_patterns(pairs: list[tuple[str, str]]) -> list[dict]:
    """Split the trailing (pattern, line*, snippet, fix?, docs?) groups out
    of a parsed success-contract line list into one dict per group."""
    groups: list[dict] = []
    current: dict | None = None
    for key, value in pairs:
        if key == "pattern":
            current = {
                "pattern": value,
                "line": [],
                "snippet": None,
                "fix": None,
                "docs": None,
            }
            groups.append(current)
        elif current is not None and key == "line":
            current["line"].append(value)
        elif current is not None and key in ("snippet", "fix", "docs"):
            current[key] = value
    return groups


class TestSuccessContractShape:
    def test_header_lines_present_in_order_python(self, tmp_path: Path):
        src = tmp_path / "test_x.py"
        src.write_text('driver.get("https://example.com")\n')
        result = runner.invoke(app, ["convert", str(src)])

        pairs = parse_contract_lines(result.stdout)
        header_keys = [k for k, _ in pairs[:5]]
        assert header_keys == [
            "status",
            "input",
            "output",
            "conversions",
            "unconverted",
        ]
        assert dict(pairs)["status"] == "success"

    def test_header_lines_present_in_order_rf(self, tmp_path: Path):
        src = tmp_path / "test_x.robot"
        src.write_text("*** Test Cases ***\nTest\n    Click Element    id:foo\n")
        result = runner.invoke(app, ["convert", str(src)])

        pairs = parse_contract_lines(result.stdout)
        header_keys = [k for k, _ in pairs[:5]]
        assert header_keys == [
            "status",
            "input",
            "output",
            "conversions",
            "unconverted",
        ]
        assert dict(pairs)["status"] == "success"

    def test_unconverted_count_matches_pattern_group_count(self, tmp_path: Path):
        src = tmp_path / "test_x.robot"
        src.write_text(
            "*** Test Cases ***\nTest\n"
            "    Mouse Down    id:upload\n"
            "    Handle Alert\n"
            "    Click Element    id:foo\n"
        )
        result = runner.invoke(app, ["convert", str(src)])

        pairs = parse_contract_lines(result.stdout)
        header = {k: v for k, v in pairs if k in ("status", "unconverted")}
        groups = group_into_patterns(pairs)

        assert header["status"] == "success"
        assert int(header["unconverted"]) == len(groups)
        assert len(groups) == 2

    def test_every_pattern_group_has_a_snippet(self, tmp_path: Path):
        src = tmp_path / "test_x.py"
        src.write_text(
            "driver.switch_to.frame('f')\ndriver.add_cookie({'name': 'x'})\n"
        )
        result = runner.invoke(app, ["convert", str(src)])

        groups = group_into_patterns(parse_contract_lines(result.stdout))
        assert len(groups) >= 1
        for g in groups:
            assert g["snippet"] is not None
            assert g["snippet"] != ""


class TestConversionsCountExcludesUnsupported:
    """Regression guard, at the full CLI level, for the bug fixed in this
    session: `conversions` must never include unsupported/residue-only
    patterns — a file with zero real conversions must report `conversions: 0`."""

    def test_rf_unsupported_only_file(self, tmp_path: Path):
        src = tmp_path / "test_x.robot"
        src.write_text(
            "*** Test Cases ***\nTest\n    Mouse Down    id:upload\n    Handle Alert\n"
        )
        result = runner.invoke(app, ["convert", str(src)])

        pairs = {
            k: v for k, v in parse_contract_lines(result.stdout) if k == "conversions"
        }
        assert pairs["conversions"] == "0"

    def test_python_unsupported_only_file(self, tmp_path: Path):
        src = tmp_path / "test_x.py"
        src.write_text("driver.switch_to.frame('f')\n")
        result = runner.invoke(app, ["convert", str(src)])

        pairs = {
            k: v for k, v in parse_contract_lines(result.stdout) if k == "conversions"
        }
        assert pairs["conversions"] == "0"


class TestPatternTypeRegistry:
    def test_all_observed_pattern_types_are_registered(self, tmp_path: Path):
        """Exercise a mix of constructs across both engines and confirm
        every pattern_type that comes out is a documented one — an
        unregistered pattern_type means the spec's table is out of date."""
        py_src = tmp_path / "test_x.py"
        py_src.write_text(
            "driver.switch_to.frame('f')\n"
            "ActionChains(driver).click().perform()\n"
            "driver.execute_script('return 1')\n"
        )
        rf_src = tmp_path / "test_x.robot"
        rf_src.write_text(
            "*** Test Cases ***\nTest\n"
            "    Mouse Down    id:upload\n"
            "    Run Keyword And Expect Error    *    Click Element    id:foo\n"
        )

        observed = set()
        for src in (py_src, rf_src):
            result = runner.invoke(app, ["convert", str(src)])
            groups = group_into_patterns(parse_contract_lines(result.stdout))
            observed.update(g["pattern"] for g in groups)

        assert observed, "expected at least one pattern to be emitted"
        assert observed <= KNOWN_PATTERN_TYPES, (
            f"unregistered pattern_type(s) found: {observed - KNOWN_PATTERN_TYPES} "
            "— update spec/stdout-contract.md's Pattern types table"
        )

    def test_catch_all_patterns_never_duplicate_snippet_into_fix(self, tmp_path: Path):
        rf_src = tmp_path / "test_x.robot"
        # An unsupported nested keyword: the meta-keyword is converted where it
        # can be, so this needs one the main pass genuinely cannot handle.
        rf_src.write_text(
            "*** Test Cases ***\nTest\n"
            "    Run Keyword And Expect Error    *    Mouse Down    id:up\n"
        )
        result = runner.invoke(app, ["convert", str(rf_src)])
        groups = group_into_patterns(parse_contract_lines(result.stdout))

        catch_all = [g for g in groups if g["pattern"] in CATCH_ALL_PATTERN_TYPES]
        assert catch_all, "expected at least one catch-all residue pattern"
        for g in catch_all:
            if g["fix"] is not None:
                assert g["snippet"] != g["fix"]


class TestNoEmbeddedNewlines:
    """A `snippet`/`fix` containing a raw newline would silently corrupt
    the line-based contract for any consumer — confirmed not to happen
    today, pinned here so it can't regress."""

    def test_multiline_source_construct_produces_single_line_snippet(
        self, tmp_path: Path
    ):
        src = tmp_path / "test_x.py"
        src.write_text(
            "ActionChains(driver) \\\n"
            "    .move_to_element(elem) \\\n"
            "    .click() \\\n"
            "    .perform()\n"
        )
        result = runner.invoke(app, ["convert", str(src)])
        groups = group_into_patterns(parse_contract_lines(result.stdout))

        assert groups, "expected the multi-line ActionChains call to be flagged"
        for g in groups:
            assert "\n" not in g["snippet"]
            if g["fix"]:
                assert "\n" not in g["fix"]

    def test_no_line_in_full_stdout_has_embedded_key_colon_ambiguity(
        self, tmp_path: Path
    ):
        """A `fix` value containing "See: <url>" must not be mistaken for a
        second key:value pair by a first-colon-only parser."""
        src = tmp_path / "test_x.py"
        src.write_text("driver.switch_to.frame('f')\n")
        result = runner.invoke(app, ["convert", str(src)])

        pairs = parse_contract_lines(result.stdout)
        fix_values = [v for k, v in pairs if k == "fix"]
        assert any(
            "See:" in v or "http" in v for v in fix_values
        ), "expected a fix value containing an embedded colon to exercise this case"
