"""`portwright convert <folder>`: mirror a suite, convert what can be, copy the rest."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from portwright.cli.main import app

pytestmark = pytest.mark.unit

runner = CliRunner()
RF_PROJECT = Path(__file__).parent.parent / "fixtures" / "multi_file_rf_project"
PY_PROJECT = Path(__file__).parent.parent / "fixtures" / "multi_file_project"


def _blocks(stdout: str) -> list[dict[str, str]]:
    """Split stdout into blocks, each starting at a `status:` or `summary:` line."""
    blocks: list[dict[str, str]] = []
    for line in stdout.splitlines():
        key, sep, value = line.partition(": ")
        if not sep:
            continue
        if key in ("status", "summary"):
            blocks.append({})
        blocks[-1].setdefault(key, value)
    return blocks


def _suite(tmp_path: Path) -> Path:
    suite = tmp_path / "suite"
    suite.mkdir()
    for path in RF_PROJECT.rglob("*"):
        if path.is_file():
            target = suite / path.relative_to(RF_PROJECT)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    (suite / "data.csv").write_text("user,password\n")
    (suite / ".git").mkdir()
    (suite / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (suite / "__pycache__").mkdir()
    (suite / "__pycache__" / "x.pyc").write_bytes(b"\0")
    return suite


def test_mirrors_the_folder_converting_supported_files_and_copying_the_rest(
    tmp_path: Path,
) -> None:
    suite = _suite(tmp_path)
    result = runner.invoke(app, ["convert", str(suite)])
    assert result.exit_code == 0, result.output

    out = tmp_path / "suite_playwright"
    written = sorted(
        p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()
    )
    assert written == [
        "data.csv",
        "migration_report.md",
        "resources/common.resource",
        "resources/login_keywords.resource",
        "test_login.robot",
        "test_search.robot",
    ]
    assert (out / "data.csv").read_text() == "user,password\n"
    settings = (out / "resources" / "common.resource").read_text().splitlines()
    assert ["Library", "Browser"] in [line.split() for line in settings]


def test_one_block_per_file_then_a_summary(tmp_path: Path) -> None:
    suite = _suite(tmp_path)
    out = tmp_path / "converted"
    result = runner.invoke(app, ["convert", str(suite), str(out)])
    blocks = _blocks(result.stdout)

    files, summary = blocks[:-1], blocks[-1]
    assert [b["status"] for b in files] == ["success"] * 4
    assert summary["summary"] == "folder"
    assert summary["input"] == str(suite)
    assert summary["output"] == str(out)
    assert summary["files"] == "4"
    assert summary["failed"] == "0"
    assert summary["copied"] == "1"
    assert int(summary["conversions"]) == sum(int(b["conversions"]) for b in files)
    assert int(summary["unconverted"]) == sum(int(b["unconverted"]) for b in files)


def test_same_output_as_converting_each_file_with_the_folder_as_project_root(
    tmp_path: Path,
) -> None:
    """The folder is the project root by default, and one pipeline serves every
    file without carrying state from one to the next."""
    suite = _suite(tmp_path)
    folder_out = tmp_path / "folder"
    runner.invoke(app, ["convert", str(suite), str(folder_out)])
    for source in [*suite.rglob("*.robot"), *suite.rglob("*.resource")]:
        single = tmp_path / "single" / source.relative_to(suite)
        single.parent.mkdir(parents=True, exist_ok=True)
        result = runner.invoke(
            app,
            [
                "convert",
                str(source),
                str(single),
                "--project-root",
                str(suite),
                "--report",
                str(tmp_path / "single.md"),
            ],
        )
        assert result.exit_code == 0, result.output
        assert (
            single.read_text() == (folder_out / source.relative_to(suite)).read_text()
        )


def test_a_failing_file_is_reported_and_the_rest_still_converts(tmp_path: Path) -> None:
    project = tmp_path / "py"
    project.mkdir()
    (project / "good.py").write_text((PY_PROJECT / "test_login.py").read_text())
    (project / "broken.py").write_text("def (:\n")
    result = runner.invoke(app, ["convert", str(project)])

    assert result.exit_code == 1
    blocks = _blocks(result.stdout)
    assert blocks[0]["status"] == "error"
    assert blocks[0]["input"] == str(project / "broken.py")
    assert blocks[1]["status"] == "success"
    assert blocks[-1]["failed"] == "1"
    assert blocks[-1]["files"] == "2"
    assert not (tmp_path / "py_playwright" / "broken.py").exists()
    assert "page.locator" in (tmp_path / "py_playwright" / "good.py").read_text()


def test_report_goes_where_asked(tmp_path: Path) -> None:
    suite = _suite(tmp_path)
    report = tmp_path / "reports" / "r.md"
    report.parent.mkdir()
    result = runner.invoke(app, ["convert", str(suite), "--report", str(report)])
    assert result.exit_code == 0, result.output
    assert report.read_text().count("**Conversions:**") == 4
    assert not (tmp_path / "suite_playwright" / "migration_report.md").exists()


def test_output_that_is_a_file_is_refused(tmp_path: Path) -> None:
    suite = _suite(tmp_path)
    taken = tmp_path / "taken"
    taken.write_text("x")
    result = runner.invoke(app, ["convert", str(suite), str(taken)])
    assert result.exit_code == 1
    assert _blocks(result.stdout)[0]["status"] == "error"
