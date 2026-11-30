"""
Handle unsupported keywords by commenting them out with explanatory notes.

This module provides functionality to detect and comment out SeleniumLibrary
keywords that cannot be automatically converted to Browser library equivalents.
"""

from dataclasses import dataclass

from .keyword_mappings import UNSUPPORTED_KEYWORDS


@dataclass
class UnsupportedKeyword:
    """
    Represents an unsupported keyword that needs manual conversion.

    Attributes:
        keyword: The SeleniumLibrary keyword name
        reason: Explanation of why it's unsupported
        original_line: The original keyword call line
        line_number: Line number in the original file (if known)
    """

    keyword: str
    reason: str
    original_line: str
    line_number: int | None = None


def is_unsupported(keyword: str) -> bool:
    """
    Check if a keyword is in the unsupported list.

    Args:
        keyword: Keyword name to check

    Returns:
        True if keyword is unsupported, False otherwise
    """
    return keyword.strip() in UNSUPPORTED_KEYWORDS


def get_unsupported_reason(keyword: str) -> str:
    """
    Get the reason why a keyword is unsupported.

    Args:
        keyword: The unsupported keyword name

    Returns:
        Explanation string for the unsupported keyword
    """
    return UNSUPPORTED_KEYWORDS.get(
        keyword.strip(), "No direct Browser library equivalent."
    )


def create_commented_keyword(keyword: str, args: list[str], reason: str) -> str:
    """
    Create a commented-out keyword call with an explanation.

    Args:
        keyword: The keyword name
        args: The keyword arguments
        reason: Explanation of why it's unsupported

    Returns:
        Commented keyword call with explanation

    Example:
        >>> create_commented_keyword("Select Frame", ["id:mainframe"], "Frame handling differs")
        '# TODO: Manual conversion required\\n#   Original: Select Frame    id:mainframe\\n#   Reason: Frame handling differs'
    """
    # Format arguments as tab-separated (Robot Framework style)
    args_str = "    ".join(args) if args else ""
    original = f"{keyword}    {args_str}".strip()

    return f"""# TODO: Manual conversion required - SeleniumLibrary keyword not auto-convertible
#   Original: {original}
#   Reason: {reason}"""


def format_unsupported_for_report(unsupported: UnsupportedKeyword) -> dict[str, str]:
    """
    Format an unsupported keyword for inclusion in the migration report.

    Args:
        unsupported: The UnsupportedKeyword instance

    Returns:
        Dictionary with formatted information for the report
    """
    return {
        "keyword": unsupported.keyword,
        "reason": unsupported.reason,
        "original_line": unsupported.original_line,
        "line_number": (
            str(unsupported.line_number) if unsupported.line_number else "Unknown"
        ),
    }
