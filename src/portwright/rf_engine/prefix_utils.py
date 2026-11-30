"""Shared keyword-name prefix stripping, used by both the main transformer
and the residue detector — kept out of transformer.py to avoid a circular
import (the residue detector needs it and is wired into the transformer).
"""


def strip_library_prefix(keyword: str) -> str:
    """
    Strip library prefix from keyword name.

    Args:
        keyword: Keyword name that may include a library prefix (e.g., "SeleniumLibrary.Wait Until Element Is Visible")

    Returns:
        Bare keyword name without prefix (e.g., "Wait Until Element Is Visible")
    """
    # Handle library prefix pattern: "LibraryName.Keyword"
    # Split on the last dot
    if "." in keyword:
        parts = keyword.rsplit(".", 1)
        if len(parts) == 2:
            library_part = parts[0].strip()
            keyword_part = parts[1].strip()
            # Only strip SeleniumLibrary prefix (we're migrating TO Browser, so don't strip that)
            if library_part in ("SeleniumLibrary", "Selenium"):
                return keyword_part
    return keyword
