"""
Conversion pipeline orchestrator for Selenium → Playwright transformation.

Supports both Python files (.py) and Robot Framework files (.robot, .resource).
Deterministic AST-based conversion only — no LLM verification.
"""

import logging
from enum import Enum
from pathlib import Path
from typing import NamedTuple

from ..ast_engine.transformer import SeleniumToPlaywrightTransformer
from ..reporting.models import NOT_CONVERSIONS, UnconvertedPattern
from ..rf_engine import RobotFrameworkTransformer
from ..rf_engine.locator_flow import LocatorUses, analyze, project_models

logger = logging.getLogger(__name__)


class FileType(Enum):
    """Supported file types for conversion."""

    PYTHON = "python"
    ROBOT_FRAMEWORK = "robot"


class ConversionResult(NamedTuple):
    """Result of a conversion operation."""

    code: str
    """The converted Playwright code"""

    unconverted_patterns: list[UnconvertedPattern]
    """Patterns that need manual conversion"""

    ast_stats: dict[str, int] | None = None
    """Raw per-engine conversion statistics (informational; keys vary by engine)"""

    conversions: int = 0
    """Authoritative count of successful conversions for the stdout contract.

    Deliberately not `sum(ast_stats.values())` — RF's stats dict includes an
    `unsupported_keywords` counter alongside the real conversion counters,
    which isn't a conversion at all (it's tracked identically in
    `unconverted_patterns`). Each engine computes this field itself so the
    CLI never has to guess which stat keys count.
    """


class ConversionPipeline:
    """
    Orchestrates AST transformation for Python and Robot Framework files.

    Example:
        pipeline = ConversionPipeline()
        result = pipeline.convert(selenium_code, file_path=Path("test.py"))
        print(result.code)
    """

    def __init__(
        self,
        default_prefix: str | None = None,
        project_root: Path | None = None,
        project_uses: LocatorUses | None = None,
    ) -> None:
        """Initialize conversion pipeline.

        Args:
            default_prefix: Strategy for unprefixed RF locators (default: match as
                SeleniumLibrary does, by id or name)
            project_root: Robot Framework project the converted files belong to.
                Locators defined in one file and used in another are then
                rewritten; without it only a file's own uses count.
            project_uses: The same, already analysed (for many files at once).
        """
        if project_uses is None and project_root is not None:
            project_uses = analyze(project_models(project_root), whole_project=True)
        self.ast_transformer = SeleniumToPlaywrightTransformer()
        self.rf_transformer = RobotFrameworkTransformer(
            default_prefix=default_prefix, project_uses=project_uses
        )

    def convert(
        self,
        code: str,
        file_path: Path | None = None,
    ) -> ConversionResult:
        """
        Convert Selenium code to Playwright (Python or Robot Framework).

        Automatically detects file type based on file extension and routes
        to the appropriate transformer.

        Args:
            code: Selenium source code (Python or Robot Framework)
            file_path: Optional file path (used for file type detection)

        Returns:
            ConversionResult with converted code and unconverted patterns
        """
        file_type = self._detect_file_type(file_path)

        if file_type == FileType.ROBOT_FRAMEWORK:
            return self._convert_robot_framework(code, file_path)
        else:
            return self._convert_python(code, file_path)

    def _detect_file_type(self, file_path: Path | None) -> FileType:
        """Detect file type based on extension."""
        if file_path is None:
            return FileType.PYTHON

        suffix = file_path.suffix.lower()
        if suffix in (".robot", ".resource"):
            return FileType.ROBOT_FRAMEWORK

        return FileType.PYTHON

    def _convert_python(
        self,
        code: str,
        file_path: Path | None = None,
    ) -> ConversionResult:
        """Convert Python Selenium code to Playwright."""
        ast_output = self.ast_transformer.convert_code(code)
        ast_stats = self.ast_transformer.get_conversion_stats()
        unconverted_patterns = self.ast_transformer.get_unconverted_patterns()

        return ConversionResult(
            code=ast_output,
            unconverted_patterns=unconverted_patterns,
            ast_stats=ast_stats,
            conversions=sum(ast_stats.values()),
        )

    def _convert_robot_framework(
        self,
        code: str,
        file_path: Path | None = None,
    ) -> ConversionResult:
        """Convert Robot Framework SeleniumLibrary code to Browser library."""
        # Pass the path through so locator-strategy inference can read variables
        # out of imported resource files, not just this one.
        rf_output = self.rf_transformer.convert_code(code, source_path=file_path)
        rf_stats = self.rf_transformer.get_conversion_stats()

        unsupported_keywords = self.rf_transformer.get_unsupported_keywords()
        unconverted_patterns: list[UnconvertedPattern] = []

        for unsupported in unsupported_keywords:
            pattern = UnconvertedPattern(
                pattern_type="unsupported_keyword",
                code_snippet=unsupported.original_line,
                line_numbers=(
                    [unsupported.line_number] if unsupported.line_number else None
                ),
                suggested_fix=unsupported.reason,
                docs_url=None,
            )
            unconverted_patterns.append(pattern)

        unconverted_patterns.extend(self.rf_transformer.get_unconverted_patterns())

        conversions = sum(
            count for key, count in rf_stats.items() if key not in NOT_CONVERSIONS
        )

        return ConversionResult(
            code=rf_output,
            unconverted_patterns=unconverted_patterns,
            ast_stats=rf_stats,
            conversions=conversions,
        )
