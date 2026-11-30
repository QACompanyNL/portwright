"""
Import visitor for transforming Selenium imports to Playwright imports.

Handles leave_ImportFrom node transformations.
"""

import libcst as cst

from ..cleanup_mappings import should_remove_import_statement
from ..import_mappings import (
    get_playwright_module_for_selenium_module,
    get_playwright_name_for_selenium_name,
    is_mapped_selenium_module,
)


class ImportVisitor:
    """
    Visitor methods for handling import transformations.

    This class contains all logic for converting Selenium imports
    to their Playwright equivalents.
    """

    def __init__(self, conversion_stats: dict[str, int]):
        """
        Initialize the import visitor.

        Args:
            conversion_stats: Shared statistics dictionary to track conversions
        """
        self.conversion_stats = conversion_stats
        self.has_selenium_imports = False

    def leave_ImportFrom(
        self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom
    ) -> cst.ImportFrom | cst.RemovalSentinel:
        """Transform Selenium ImportFrom statements to Playwright equivalents."""

        # Get the module name (e.g., "selenium.webdriver")
        if updated_node.module is None:
            return updated_node

        module_name = self._get_module_name(updated_node.module)

        # Check for cleanup imports that should be removed entirely
        if should_remove_import_statement(module_name):
            self.conversion_stats["cleanups_applied"] += 1
            return cst.RemovalSentinel.REMOVE

        # Check if this is a Selenium import
        if not module_name.startswith("selenium"):
            return updated_node

        self.has_selenium_imports = True

        # A module absent from IMPORT_MAPPINGS is unknown, not "safe to
        # remove" — deleting it would leave any aliased usages (e.g. `from
        # selenium.webdriver.common import by`, used as `by.By.X`) dangling
        # with no import at all. Leave it in place; the residue detector
        # will flag the still-selenium import as unconverted.
        if not is_mapped_selenium_module(module_name):
            return updated_node

        playwright_module = get_playwright_module_for_selenium_module(module_name)

        # If module should be removed, remove the entire import
        if playwright_module is None:
            self.conversion_stats["imports_converted"] += 1
            return cst.RemovalSentinel.REMOVE

        # Convert the module name
        new_module = self._build_module_node(playwright_module)

        # Handle import names (what's being imported from the module)
        if updated_node.names and not isinstance(updated_node.names, cst.ImportStar):
            new_names = []
            seen_names: set[str] = set()

            for import_alias in updated_node.names:
                if isinstance(import_alias, cst.ImportAlias):
                    name = (
                        import_alias.name.value
                        if isinstance(import_alias.name, cst.Name)
                        else str(import_alias.name)
                    )
                    playwright_name = get_playwright_name_for_selenium_name(name)

                    # Skip imports that should be removed
                    if playwright_name is None:
                        continue

                    # Skip duplicates (e.g. multiple Selenium exceptions mapping
                    # to the same Playwright name)
                    if playwright_name in seen_names:
                        continue
                    seen_names.add(playwright_name)

                    # Create new import alias with converted name
                    new_import_alias = import_alias.with_changes(
                        name=cst.Name(playwright_name)
                    )
                    new_names.append(new_import_alias)

            # If no names are left, remove the import
            if not new_names:
                self.conversion_stats["imports_converted"] += 1
                return cst.RemovalSentinel.REMOVE

            # Normalize commas: dropping duplicate/removed aliases can leave a
            # comma dangling on what's now the last item, which is a syntax
            # error without surrounding parentheses.
            for i, alias in enumerate(new_names):
                if i == len(new_names) - 1:
                    new_names[i] = alias.with_changes(comma=cst.MaybeSentinel.DEFAULT)
                elif alias.comma is cst.MaybeSentinel.DEFAULT:
                    new_names[i] = alias.with_changes(
                        comma=cst.Comma(whitespace_after=cst.SimpleWhitespace(" "))
                    )

            updated_node = updated_node.with_changes(module=new_module, names=new_names)
        else:
            updated_node = updated_node.with_changes(module=new_module)

        self.conversion_stats["imports_converted"] += 1
        return updated_node

    def _get_module_name(self, module_node: cst.BaseExpression) -> str:
        """
        Extract module name from a module node.

        Args:
            module_node: The LibCST module expression node

        Returns:
            String representation of the module name (e.g., "selenium.webdriver")
        """
        if isinstance(module_node, cst.Name):
            return module_node.value
        elif isinstance(module_node, cst.Attribute):
            # Handle dotted imports like selenium.webdriver
            parts = []
            current: cst.BaseExpression = module_node
            while isinstance(current, cst.Attribute):
                parts.append(current.attr.value)
                current = current.value
            if isinstance(current, cst.Name):
                parts.append(current.value)
            return ".".join(reversed(parts))
        else:
            return str(module_node)

    def _build_module_node(self, module_string: str) -> cst.Name | cst.Attribute:
        """
        Build a LibCST module node from a dotted module string.

        Args:
            module_string: Module name like "playwright.sync_api"

        Returns:
            LibCST Name or Attribute node representing the module
        """
        module_parts = module_string.split(".")
        if len(module_parts) == 1:
            return cst.Name(module_parts[0])
        else:
            # Build nested attributes: playwright.sync_api
            current: cst.Name | cst.Attribute = cst.Name(module_parts[0])
            for part in module_parts[1:]:
                current = cst.Attribute(value=current, attr=cst.Name(part))
            return current
