"""
Unit tests for Robot Framework dependency analyzer.
"""

from pathlib import Path

from portwright.rf_engine.dependency_analyzer import DependencyAnalyzer


class TestDependencyAnalyzer:
    """Test dependency extraction from Robot Framework files."""

    def test_single_resource_import(self, tmp_path: Path) -> None:
        """A .robot file importing one .resource file."""
        common = tmp_path / "common.resource"
        common.write_text("*** Keywords ***\nCommon Keyword\n    Log    hello\n")
        main = tmp_path / "main.robot"
        main.write_text(
            f"*** Settings ***\n"
            f"Resource    {common.name}\n"
            f"\n"
            f"*** Test Cases ***\n"
            f"Test\n"
            f"    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert graph.root == main
        assert len(graph.resources) == 1
        assert graph.resources[0].resolve() == common.resolve()
        assert len(graph.errors) == 0

    def test_transitive_resource_import(self, tmp_path: Path) -> None:
        """A .resource file that itself imports another .resource file."""
        base = tmp_path / "base.resource"
        base.write_text("*** Keywords ***\nBase\n    Log    base\n")

        middle = tmp_path / "middle.resource"
        middle.write_text(
            f"*** Settings ***\n"
            f"Resource    {base.name}\n"
            f"\n"
            f"*** Keywords ***\n"
            f"Middle\n"
            f"    Base\n"
        )

        main = tmp_path / "main.robot"
        main.write_text(
            f"*** Settings ***\n"
            f"Resource    {middle.name}\n"
            f"\n"
            f"*** Test Cases ***\n"
            f"Test\n"
            f"    Middle\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.resources) == 2
        assert base.resolve() in {p.resolve() for p in graph.resources}
        assert middle.resolve() in {p.resolve() for p in graph.resources}
        assert len(graph.errors) == 0

    def test_variables_import(self, tmp_path: Path) -> None:
        """A .robot file importing a Python variables file."""
        vars_py = tmp_path / "test_data.py"
        vars_py.write_text("FOO = 'bar'\n")

        main = tmp_path / "main.robot"
        main.write_text(
            f"*** Settings ***\n"
            f"Variables    {vars_py.name}\n"
            f"\n"
            f"*** Test Cases ***\n"
            f"Test\n"
            f"    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.variables) == 1
        assert graph.variables[0].resolve() == vars_py.resolve()

    def test_local_library_import(self, tmp_path: Path) -> None:
        """A .robot file importing a local .py library by path."""
        lib_py = tmp_path / "my_lib.py"
        lib_py.write_text("class my_lib:\n    def keyword(self): pass\n")

        main = tmp_path / "main.robot"
        main.write_text(
            f"*** Settings ***\n"
            f"Library    {lib_py.name}\n"
            f"\n"
            f"*** Test Cases ***\n"
            f"Test\n"
            f"    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.local_libraries) == 1
        assert graph.local_libraries[0].resolve() == lib_py.resolve()

    def test_external_library_import(self, tmp_path: Path) -> None:
        """External libraries are listed by name, not resolved to paths."""
        main = tmp_path / "main.robot"
        main.write_text(
            "*** Settings ***\n"
            "Library    SeleniumLibrary\n"
            "Library    Browser\n"
            "\n"
            "*** Test Cases ***\n"
            "Test\n"
            "    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert "SeleniumLibrary" in graph.external_libraries
        assert "Browser" in graph.external_libraries
        assert "BuiltIn" not in graph.external_libraries  # Built-in, ignored
        assert len(graph.local_libraries) == 0

    def test_relative_path_import(self, tmp_path: Path) -> None:
        """Resource imports with relative paths are resolved correctly."""
        shared = tmp_path / "shared" / "global.resource"
        shared.parent.mkdir(parents=True)
        shared.write_text("*** Keywords ***\nGlobal\n    Log    global\n")

        main = tmp_path / "main.robot"
        main.write_text(
            "*** Settings ***\n"
            "Resource    ./shared/global.resource\n"
            "\n"
            "*** Test Cases ***\n"
            "Test\n"
            "    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.resources) == 1
        assert graph.resources[0].resolve() == shared.resolve()

    def test_parent_directory_import(self, tmp_path: Path) -> None:
        """Resource imports with '../' are resolved correctly."""
        shared = tmp_path / "shared.resource"
        shared.write_text("*** Keywords ***\nShared\n    Log    shared\n")

        subdir = tmp_path / "tests"
        subdir.mkdir()
        main = subdir / "main.robot"
        main.write_text(
            "*** Settings ***\n"
            "Resource    ../shared.resource\n"
            "\n"
            "*** Test Cases ***\n"
            "Test\n"
            "    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.resources) == 1
        assert graph.resources[0].resolve() == shared.resolve()

    def test_missing_resource_import(self, tmp_path: Path) -> None:
        """Missing resource imports are reported as errors."""
        main = tmp_path / "main.robot"
        main.write_text(
            "*** Settings ***\n"
            "Resource    missing.resource\n"
            "\n"
            "*** Test Cases ***\n"
            "Test\n"
            "    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.resources) == 0
        assert len(graph.errors) == 1
        assert "missing.resource" in graph.errors[0]

    def test_cycle_detection(self, tmp_path: Path) -> None:
        """Circular resource imports are detected and reported."""
        a = tmp_path / "a.resource"
        b = tmp_path / "b.resource"

        a.write_text(f"*** Settings ***\nResource    {b.name}\n")
        b.write_text(f"*** Settings ***\nResource    {a.name}\n")

        main = tmp_path / "main.robot"
        main.write_text(f"*** Settings ***\nResource    {a.name}\n")

        graph = DependencyAnalyzer.analyze(main)

        # Both resources should still be listed
        assert len(graph.resources) == 2
        # But a cycle error should be reported
        assert any("Cycle detected" in e for e in graph.errors)

    def test_all_files_method(self, tmp_path: Path) -> None:
        """DependencyGraph.all_files() returns the union of all file deps."""
        res = tmp_path / "common.resource"
        res.write_text("*** Keywords ***\nK\n    Log    k\n")
        var = tmp_path / "vars.py"
        var.write_text("X = 1\n")
        lib = tmp_path / "lib.py"
        lib.write_text("class lib:\n    pass\n")

        main = tmp_path / "main.robot"
        main.write_text(
            f"*** Settings ***\n"
            f"Resource    {res.name}\n"
            f"Variables    {var.name}\n"
            f"Library    {lib.name}\n"
            f"\n"
            f"*** Test Cases ***\n"
            f"Test\n"
            f"    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)
        all_files = graph.all_files()

        assert len(all_files) == 3
        assert res.resolve() in {p.resolve() for p in all_files}
        assert var.resolve() in {p.resolve() for p in all_files}
        assert lib.resolve() in {p.resolve() for p in all_files}

    def test_resource_without_extension(self, tmp_path: Path) -> None:
        """Resource imports without extension are resolved by trying .resource and .robot."""
        common = tmp_path / "common.resource"
        common.write_text("*** Keywords ***\nK\n    Log    k\n")

        main = tmp_path / "main.robot"
        main.write_text(
            "*** Settings ***\n"
            "Resource    common\n"
            "\n"
            "*** Test Cases ***\n"
            "Test\n"
            "    Log    world\n"
        )

        graph = DependencyAnalyzer.analyze(main)

        assert len(graph.resources) == 1
        assert graph.resources[0].resolve() == common.resolve()

    def test_empty_file(self, tmp_path: Path) -> None:
        """An empty .robot file produces an empty graph with no errors."""
        main = tmp_path / "main.robot"
        main.write_text("")

        graph = DependencyAnalyzer.analyze(main)

        assert graph.root == main
        assert len(graph.resources) == 0
        assert len(graph.variables) == 0
        assert len(graph.local_libraries) == 0
        assert len(graph.external_libraries) == 0
        assert len(graph.errors) == 0
