"""Data models for reporting."""

from dataclasses import dataclass
from typing import Any


@dataclass
class UnconvertedPattern:
    """Represents a Selenium pattern that could not be auto-converted.

    Attributes:
        pattern_type: Category of the unconverted pattern (e.g. 'unsupported_keyword')
        code_snippet: The original code line that needs manual work
        line_numbers: Optional list of line numbers in the source file
        suggested_fix: Human-readable guidance on how to fix manually
        docs_url: Optional link to Playwright docs for more context
    """

    pattern_type: str
    code_snippet: str
    line_numbers: list[int] | None = None
    suggested_fix: str = ""
    docs_url: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return a dictionary representation for JSON/stdout serialization."""
        return {
            "pattern_type": self.pattern_type,
            "code_snippet": self.code_snippet,
            "line_numbers": self.line_numbers,
            "suggested_fix": self.suggested_fix,
            "docs_url": self.docs_url,
        }


#: RF counters that are not conversions: unsupported keywords are listed as
#: patterns; waits before an action on the same element are kept and only counted.
NOT_CONVERSIONS = frozenset({"unsupported_keywords", "waits_before_action"})
