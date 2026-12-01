"""
Base LibCST transformer for Selenium to Playwright conversion.

This module contains the core transformer class that preserves comments
and formatting while converting Selenium patterns to Playwright equivalents.
"""

import libcst as cst
from libcst.metadata import MetadataWrapper

from ..reporting.models import UnconvertedPattern
from .browser_options import GUIDANCE as OPTIONS_GUIDANCE
from .browser_options import collect_options_names, dropped_snippet
from .element_tracking import collect_element_bindings
from .import_mappings import PLAYWRIGHT_IMPORTS_TO_ADD
from .visitors import (
    AttributeVisitor,
    CallVisitor,
    ExceptionNameVisitor,
    ImportVisitor,
    PropertyToMethodCallVisitor,
    ResidueDetectorVisitor,
    StatementVisitor,
    TeardownVisitor,
)


class SeleniumToPlaywrightTransformer(cst.CSTTransformer):
    """
    Main transformer class for converting Selenium code to Playwright.

    This transformer implements the "Top Bun" of our sandwich architecture:
    deterministic AST transformations that handle the majority of conversion
    patterns while preserving comments and formatting.

    This class delegates to specialized visitor modules for each node type.
    """

    def __init__(self) -> None:
        super().__init__()

        # Shared conversion statistics
        self.conversion_stats = {
            "imports_converted": 0,
            "locators_converted": 0,
            "actions_converted": 0,
            "cleanups_applied": 0,
        }

        # Shared state for unsupported-pattern tracking
        self._pending_todos: list[str] = []
        self._unconverted_patterns: list[UnconvertedPattern] = []

        # Initialize visitors with shared stats and state
        self.import_visitor = ImportVisitor(self.conversion_stats)
        self.call_visitor = CallVisitor(
            self.conversion_stats, self._pending_todos, self._unconverted_patterns
        )
        self.attribute_visitor = AttributeVisitor(
            self.conversion_stats, self._pending_todos, self._unconverted_patterns
        )
        self.statement_visitor = StatementVisitor(
            self.conversion_stats, self._pending_todos, self._unconverted_patterns
        )
        self.exception_name_visitor = ExceptionNameVisitor(self.conversion_stats)
        self.teardown_visitor = TeardownVisitor(self.conversion_stats)

    def convert_code(self, source_code: str) -> str:
        """
        Main entry point for converting Selenium code to Playwright.

        Args:
            source_code: The original Selenium Python code

        Returns:
            Converted Playwright Python code with preserved formatting

        Raises:
            cst.ParserSyntaxError: If source_code is not valid Python. Callers
                (the pipeline/CLI) are responsible for reporting this as a
                failed conversion rather than papering over it — a transformer
                instance is reusable across files, so state must never leak
                between calls regardless of success or failure.
        """
        # Reset per-file state unconditionally, including on a prior failed call
        self._pending_todos.clear()
        self._unconverted_patterns.clear()
        self.import_visitor.has_selenium_imports = False
        self.statement_visitor.driver_renamed_to_page = False
        for key in self.conversion_stats:
            self.conversion_stats[key] = 0

        # Parse the source code into a LibCST tree (full module, not expression)
        source_tree = cst.parse_module(source_code)
        # Which names hold elements, from the original Selenium code
        self.attribute_visitor.element_bindings = collect_element_bindings(source_tree)
        self.statement_visitor.options_names = collect_options_names(source_tree)
        self.statement_visitor.dropped_options.clear()

        # Apply main transformations (by applying each visitor)
        converted_tree = source_tree.visit(self)

        # Option settings removed with no browser setup in this file to carry
        # them: still reported, never dropped silently
        leftover = self.statement_visitor.dropped_options
        if leftover:
            self._unconverted_patterns.append(
                UnconvertedPattern(
                    pattern_type="browser_options",
                    code_snippet=dropped_snippet(leftover, None),
                    suggested_fix=OPTIONS_GUIDANCE,
                )
            )
            leftover.clear()

        # Apply post-processing: wrap properties in method calls where needed
        # Use MetadataWrapper to provide parent node information
        property_call_visitor = PropertyToMethodCallVisitor()
        wrapped_tree = MetadataWrapper(converted_tree)
        converted_tree = wrapped_tree.visit(property_call_visitor)

        # Apply teardown cleanup generation
        converted_tree = converted_tree.visit(self.teardown_visitor)

        # Final catch-all pass: flag any Selenium references that survived
        # every prior pass untouched (e.g. star-unpacked locator tuples,
        # plain `import selenium...` statements) instead of letting them
        # pass through silently.
        residue_detector = ResidueDetectorVisitor(
            driver_was_renamed=self.statement_visitor.driver_renamed_to_page
        )
        converted_tree = converted_tree.visit(residue_detector)
        self._unconverted_patterns.extend(residue_detector.unconverted_patterns)

        # Convert back to code
        converted_code: str = converted_tree.code

        return converted_code

    def get_conversion_stats(self) -> dict[str, int]:
        """Return statistics about the conversion process."""
        return self.conversion_stats.copy()

    def get_unconverted_patterns(self) -> list[UnconvertedPattern]:
        """Return unconverted patterns found during the last convert_code() call."""
        return list(self._unconverted_patterns)

    def _add_playwright_imports(self, tree: cst.Module) -> cst.Module:
        """Add the Playwright imports after the module docstring and any
        ``from __future__`` imports: above a docstring it would stop being one,
        and a ``__future__`` import must come first."""
        body = list(tree.body)
        index = 0
        if body and _is_docstring(body[0]):
            index = 1
        while index < len(body) and _is_future_import(body[index]):
            index += 1

        new_imports: list[cst.BaseStatement] = []
        for import_line in PLAYWRIGHT_IMPORTS_TO_ADD:
            new_imports.append(cst.parse_statement(import_line))
        if index > 0 and isinstance(new_imports[0], cst.SimpleStatementLine):
            new_imports[0] = new_imports[0].with_changes(
                leading_lines=[cst.EmptyLine()]
            )

        return tree.with_changes(body=body[:index] + new_imports + body[index:])

    # Delegate to visitor modules

    def leave_Module(
        self, original_node: cst.Module, updated_node: cst.Module
    ) -> cst.Module:
        """Add Playwright imports at the module level if we found Selenium code."""
        if self.import_visitor.has_selenium_imports:
            return self._add_playwright_imports(updated_node)
        return updated_node

    def visit_ImportFrom(self, node: cst.ImportFrom) -> bool:
        """
        Don't descend into ImportFrom subtrees.

        ImportVisitor reconstructs the module path and import names from
        scratch, so it doesn't need child nodes pre-transformed — and if we
        let ExceptionNameVisitor's leave_Name rename e.g. NoSuchElementException
        inside the import statement itself, ImportVisitor's name lookup would
        see the already-renamed value instead of the original Selenium name.
        """
        return False

    def leave_ImportFrom(
        self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom
    ) -> cst.ImportFrom | cst.RemovalSentinel:
        """Delegate to ImportVisitor."""
        return self.import_visitor.leave_ImportFrom(original_node, updated_node)

    def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> cst.Name:
        """Delegate to ExceptionNameVisitor."""
        return self.exception_name_visitor.leave_Name(original_node, updated_node)

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        """Delegate to CallVisitor."""
        return self.call_visitor.leave_Call(original_node, updated_node)

    def leave_Attribute(
        self, original_node: cst.Attribute, updated_node: cst.Attribute
    ) -> cst.BaseExpression:
        """Delegate to AttributeVisitor."""
        return self.attribute_visitor.leave_Attribute(original_node, updated_node)

    def leave_SimpleStatementLine(
        self,
        original_node: cst.SimpleStatementLine,
        updated_node: cst.SimpleStatementLine,
    ) -> (
        cst.SimpleStatementLine
        | cst.RemovalSentinel
        | cst.FlattenSentinel[cst.BaseStatement]
    ):
        """Delegate to StatementVisitor for full statement removal and splitting."""
        return self.statement_visitor.leave_SimpleStatementLine(
            original_node, updated_node
        )

    def leave_Assign(
        self, original_node: cst.Assign, updated_node: cst.Assign
    ) -> cst.Assign:
        """Delegate to StatementVisitor for assignment target transformation."""
        return self.statement_visitor.leave_Assign(original_node, updated_node)

    def leave_With(self, original_node: cst.With, updated_node: cst.With) -> cst.With:
        """Delegate to StatementVisitor for `with webdriver.Chrome() as driver:` handling."""
        return self.statement_visitor.leave_With(original_node, updated_node)


def _is_docstring(statement: cst.BaseStatement) -> bool:
    """A bare string literal statement: the module docstring when it comes first."""
    return (
        isinstance(statement, cst.SimpleStatementLine)
        and len(statement.body) == 1
        and isinstance(statement.body[0], cst.Expr)
        and isinstance(
            statement.body[0].value, cst.SimpleString | cst.ConcatenatedString
        )
    )


def _is_future_import(statement: cst.BaseStatement) -> bool:
    return (
        isinstance(statement, cst.SimpleStatementLine)
        and len(statement.body) == 1
        and isinstance(statement.body[0], cst.ImportFrom)
        and isinstance(statement.body[0].module, cst.Name)
        and statement.body[0].module.value == "__future__"
    )
