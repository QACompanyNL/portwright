"""
Regression tests for the `convert` command's stdout error contract.

Found via the stdout-contract audit: pre-flight validation failures (file
not found, unsupported extension, output folder inside the input) printed only to
stderr via Rich and exited non-zero — stdout was completely empty. Only
exceptions raised *during* conversion went through the documented
`status: error` / `input:` / `error:` contract. An agent parsing stdout
for `status: error` would see nothing at all for these cases, forcing it
to also handle "empty stdout + nonzero exit" as an unwritten second error
shape. Every failure path must now emit the same stdout contract.
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from portwright.cli.main import app

pytestmark = pytest.mark.unit

runner = CliRunner()


def _lines(output: str) -> dict[str, str]:
    """Parse simple `key: value` lines into a dict (last write wins)."""
    result: dict[str, str] = {}
    for line in output.splitlines():
        if ": " in line:
            key, _, value = line.partition(": ")
            result[key] = value
    return result


class TestFileNotFoundErrorContract:
    def test_emits_status_error_to_stdout(self, tmp_path: Path):
        missing = tmp_path / "does_not_exist.py"
        result = runner.invoke(app, ["convert", str(missing)])

        assert result.exit_code == 1
        parsed = _lines(result.stdout)
        assert parsed["status"] == "error"
        assert parsed["input"] == str(missing)
        assert "error" in parsed

    def test_stdout_not_empty(self, tmp_path: Path):
        missing = tmp_path / "does_not_exist.py"
        result = runner.invoke(app, ["convert", str(missing)])
        assert result.stdout.strip() != ""


class TestOutputInsideInputFolderErrorContract:
    """A folder is valid input (see test_cli_folder.py), but its output may
    not sit inside it: the next run would convert its own output."""

    def test_emits_status_error_to_stdout(self, tmp_path: Path):
        result = runner.invoke(app, ["convert", str(tmp_path), str(tmp_path / "out")])

        assert result.exit_code == 1
        parsed = _lines(result.stdout)
        assert parsed["status"] == "error"
        assert "outside the input" in parsed["error"]


class TestUnsupportedExtensionErrorContract:
    def test_emits_status_error_to_stdout(self, tmp_path: Path):
        bad_file = tmp_path / "notes.txt"
        bad_file.write_text("hello")
        result = runner.invoke(app, ["convert", str(bad_file)])

        assert result.exit_code == 1
        parsed = _lines(result.stdout)
        assert parsed["status"] == "error"
        assert ".txt" in parsed["error"]


class TestSuccessContractUnaffected:
    def test_successful_conversion_still_reports_status_success(self, tmp_path: Path):
        src = tmp_path / "test_login.py"
        src.write_text('driver.get("https://example.com")\n')
        output = tmp_path / "test_login_playwright.py"

        result = runner.invoke(app, ["convert", str(src), str(output)])

        assert result.exit_code == 0
        parsed = _lines(result.stdout)
        assert parsed["status"] == "success"
        assert "error" not in parsed
