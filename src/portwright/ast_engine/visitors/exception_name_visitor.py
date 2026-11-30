"""
Exception name visitor for renaming bare Selenium exception identifiers.

Handles leave_Name transformations so that `except NoSuchElementException:`
(and similar) reference the Playwright equivalent after ImportVisitor has
already rewritten the import statement itself.
"""

import libcst as cst

from ..import_mappings import SELENIUM_EXCEPTION_MAPPINGS


class ExceptionNameVisitor:
    """
    Renames bare Name nodes matching known Selenium exception class names
    to their Playwright equivalent (e.g. NoSuchElementException -> TimeoutError).

    Must not run on Name nodes inside ImportFrom statements — those are handled
    directly by ImportVisitor using the original (untransformed) names. The
    transformer skips descending into ImportFrom subtrees for this visitor.
    """

    def __init__(self, conversion_stats: dict[str, int]):
        self.conversion_stats = conversion_stats

    def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> cst.Name:
        playwright_name = SELENIUM_EXCEPTION_MAPPINGS.get(updated_node.value)
        if playwright_name is None:
            return updated_node

        return updated_node.with_changes(value=playwright_name)
