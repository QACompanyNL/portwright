"""
Robot Framework dependency analyzer.

Parses .robot and .resource files and extracts their imports
(Resource, Variables, Library) to build a dependency graph.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from robot.api import get_model
from robot.parsing.model.statements import (
    LibraryImport,
    ResourceImport,
    VariablesImport,
)


@dataclass
class DependencyGraph:
    """Result of analyzing a Robot Framework file's dependencies."""

    root: Path
    """The file that was analyzed."""

    resources: list[Path] = field(default_factory=list)
    """Transitive .resource imports, resolved to absolute paths."""

    variables: list[Path] = field(default_factory=list)
    """Variables file imports (.py), resolved to absolute paths."""

    local_libraries: list[Path] = field(default_factory=list)
    """Local .py library imports, resolved to absolute paths."""

    external_libraries: list[str] = field(default_factory=list)
    """External/pip-installed library names."""

    errors: list[str] = field(default_factory=list)
    """Missing files, cycles, or other warnings."""

    def all_files(self) -> set[Path]:
        """Return all resolved file paths (resources + variables + local libraries)."""
        return set(self.resources) | set(self.variables) | set(self.local_libraries)


class DependencyAnalyzer:
    """Analyze Robot Framework file dependencies."""

    @classmethod
    def analyze(cls, file_path: Path) -> DependencyGraph:
        """Analyze a .robot or .resource file and return its dependency graph.

        Traverses Resource imports transitively. Detects cycles and reports
        them as errors without crashing.

        Args:
            file_path: Path to the Robot Framework file.

        Returns:
            DependencyGraph with resolved imports.
        """
        graph = DependencyGraph(root=file_path)
        visited: set[Path] = set()
        cls._analyze_file(file_path, graph, visited)
        return graph

    @classmethod
    def _analyze_file(
        cls,
        file_path: Path,
        graph: DependencyGraph,
        visited: set[Path],
    ) -> None:
        """Recursively analyze a single file and update the graph."""
        resolved = file_path.resolve()
        if resolved in visited:
            graph.errors.append(
                f"Cycle detected: {file_path} is part of a circular import"
            )
            return
        visited.add(resolved)

        if not file_path.exists():
            graph.errors.append(f"File not found: {file_path}")
            return

        try:
            model = get_model(file_path)
        except Exception as exc:
            graph.errors.append(f"Failed to parse {file_path}: {exc}")
            return

        for section in model.sections:
            if not hasattr(section, "body"):
                continue
            for stmt in section.body:
                cls._process_statement(stmt, file_path, graph, visited)

    @classmethod
    def _process_statement(
        cls,
        stmt: Any,
        current_file: Path,
        graph: DependencyGraph,
        visited: set[Path],
    ) -> None:
        """Process a single import statement."""
        if isinstance(stmt, ResourceImport):
            cls._process_resource_import(stmt, current_file, graph, visited)
        elif isinstance(stmt, VariablesImport):
            cls._process_variables_import(stmt, current_file, graph)
        elif isinstance(stmt, LibraryImport):
            cls._process_library_import(stmt, current_file, graph)

    @classmethod
    def _process_resource_import(
        cls,
        stmt: ResourceImport,
        current_file: Path,
        graph: DependencyGraph,
        visited: set[Path],
    ) -> None:
        """Resolve a Resource import and recurse into it."""
        name = str(stmt.name).strip() if stmt.name else ""
        if not name:
            return

        resolved = cls._resolve_path(name, current_file)
        if resolved is None:
            graph.errors.append(
                f"Could not resolve Resource import '{name}' in {current_file}"
            )
            return

        # Robot Framework automatically appends .resource if missing, but
        # the parser may already have done that. We accept the path as-is
        # if it exists, otherwise try common extensions.
        if not resolved.exists():
            for ext in (".resource", ".robot"):
                candidate = resolved.with_suffix(ext)
                if candidate.exists():
                    resolved = candidate
                    break

        if not resolved.exists():
            graph.errors.append(
                f"Resource import '{name}' in {current_file} not found (tried {resolved})"
            )
            return

        if resolved not in graph.resources:
            graph.resources.append(resolved)
        cls._analyze_file(resolved, graph, visited)

    @classmethod
    def _process_variables_import(
        cls,
        stmt: VariablesImport,
        current_file: Path,
        graph: DependencyGraph,
    ) -> None:
        """Resolve a Variables import."""
        name = str(stmt.name).strip() if stmt.name else ""
        if not name:
            return

        resolved = cls._resolve_path(name, current_file)
        if resolved is None:
            graph.errors.append(
                f"Could not resolve Variables import '{name}' in {current_file}"
            )
            return

        # Robot Framework automatically appends .py for Variables files
        if not resolved.exists() and not resolved.suffix:
            candidate = resolved.with_suffix(".py")
            if candidate.exists():
                resolved = candidate

        if not resolved.exists():
            graph.errors.append(
                f"Variables import '{name}' in {current_file} not found (tried {resolved})"
            )
            return

        if resolved not in graph.variables:
            graph.variables.append(resolved)

    @classmethod
    def _process_library_import(
        cls,
        stmt: LibraryImport,
        current_file: Path,
        graph: DependencyGraph,
    ) -> None:
        """Resolve a Library import — distinguish local .py files from external libs."""
        name = str(stmt.name).strip() if stmt.name else ""
        if not name:
            return

        # Try to resolve as a local .py file first (even without path separator)
        resolved = cls._resolve_path(name, current_file)
        if resolved is not None:
            if not resolved.exists() and not resolved.suffix:
                candidate = resolved.with_suffix(".py")
                if candidate.exists():
                    resolved = candidate

            if resolved.exists():
                if resolved not in graph.local_libraries:
                    graph.local_libraries.append(resolved)
                return

        # If it has a path separator and didn't exist, report as missing
        if "/" in name or "\\" in name:
            graph.errors.append(f"Library import '{name}' in {current_file} not found")
            return

        # Otherwise, it's an external library (pip-installed or built-in)
        # Some common RF built-ins that are not relevant for migration
        builtins = {
            "BuiltIn",
            "Collections",
            "DateTime",
            "OperatingSystem",
            "String",
            "XML",
            "Process",
            "Screenshot",
            "Telnet",
        }
        if name not in builtins:
            if name not in graph.external_libraries:
                graph.external_libraries.append(name)

    @staticmethod
    def _resolve_path(name: str, current_file: Path) -> Path | None:
        """Resolve an import path relative to the current file's directory.

        Args:
            name: The import path as it appears in the file.
            current_file: The file containing the import.

        Returns:
            Resolved absolute Path, or None if resolution fails.
        """
        try:
            raw = Path(name)
        except Exception:
            return None

        if raw.is_absolute():
            return raw

        # Relative to the current file's directory
        current_dir = current_file.parent
        resolved = (current_dir / raw).resolve()

        return resolved
