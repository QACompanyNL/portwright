"""
Teardown visitor for adding Playwright cleanup code to teardown methods.

Handles adding proper cleanup code (page.close(), browser.close(), playwright.stop())
to tearDown/teardown_method/cleanup methods while preserving existing non-Selenium code.
"""

import libcst as cst


class TeardownVisitor(cst.CSTTransformer):
    """
    Visitor methods for populating teardown methods with Playwright cleanup code.

    This class handles:
    1. Detecting tearDown/teardown_method/cleanup methods
    2. Removing Selenium-specific statements (driver.quit(), pass)
    3. Preserving existing non-Selenium statements (database cleanup, logging, etc.)
    4. Adding Playwright cleanup calls

    Transforms:
        def tearDown(self):
            self.driver.quit()
            self.cleanup_database()
    Into:
        def tearDown(self):
            self.cleanup_database()
            self.page.close()
            self.browser.close()
            self.playwright.stop()
    """

    # Statements to remove from teardown (Selenium-specific)
    SELENIUM_TEARDOWN_METHODS = {"quit", "close"}

    def __init__(self, conversion_stats: dict[str, int]):
        """
        Initialize the teardown visitor.

        Args:
            conversion_stats: Shared statistics dictionary to track conversions
        """
        super().__init__()
        self.conversion_stats = conversion_stats

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef:
        """
        Check if this is a teardown method and add cleanup code while preserving user code.
        """
        # Check if this is a teardown method
        method_name = updated_node.name.value
        if method_name not in ("tearDown", "teardown_method", "cleanup", "tear_down"):
            return updated_node

        # Get the current body statements
        if not isinstance(updated_node.body, cst.IndentedBlock):
            return updated_node

        # Filter out Selenium statements and pass, keep user code
        preserved_statements: list[cst.BaseStatement] = []
        for stmt in updated_node.body.body:
            if not self._is_selenium_teardown_statement(
                stmt
            ) and not self._is_pass_statement(stmt):
                preserved_statements.append(stmt)

        # Generate Playwright cleanup statements
        cleanup_code = """self.page.close()
self.browser.close()
self.playwright.stop()"""
        cleanup_module = cst.parse_module(cleanup_code)
        cleanup_statements: list[cst.BaseStatement] = list(cleanup_module.body)

        # Combine: preserved user code first, then cleanup
        new_body_statements: list[cst.BaseStatement] = list(
            preserved_statements
        ) + list(cleanup_statements)

        # If we ended up with no statements (shouldn't happen), add cleanup only
        if not new_body_statements:
            new_body_statements = cleanup_statements

        # Create new function body
        new_body = cst.IndentedBlock(body=new_body_statements)

        # Track this conversion
        self.conversion_stats["cleanups_applied"] += 1

        return updated_node.with_changes(body=new_body)

    def _is_selenium_teardown_statement(self, stmt: cst.BaseStatement) -> bool:
        """
        Check if a statement is a Selenium teardown call that should be removed.

        Matches patterns like:
        - self.driver.quit()
        - self.driver.close()
        - driver.quit()
        - driver.close()
        """
        # Handle SimpleStatementLine (most common case)
        if isinstance(stmt, cst.SimpleStatementLine):
            for small_stmt in stmt.body:
                if isinstance(small_stmt, cst.Expr) and isinstance(
                    small_stmt.value, cst.Call
                ):
                    call = small_stmt.value
                    if self._is_driver_method_call(
                        call, self.SELENIUM_TEARDOWN_METHODS
                    ):
                        return True
        return False

    def _is_driver_method_call(self, call: cst.Call, method_names: set[str]) -> bool:
        """
        Check if a call is a driver method call (self.driver.method() or driver.method()).
        """
        if not isinstance(call.func, cst.Attribute):
            return False

        method_name = call.func.attr.value
        if method_name not in method_names:
            return False

        # Check if it's on driver or self.driver
        value = call.func.value

        # Pattern: driver.quit()
        if isinstance(value, cst.Name) and value.value == "driver":
            return True

        # Pattern: self.driver.quit()
        if isinstance(value, cst.Attribute):
            if (
                isinstance(value.value, cst.Name)
                and value.value.value == "self"
                and value.attr.value == "driver"
            ):
                return True

        return False

    def _is_pass_statement(self, stmt: cst.BaseStatement) -> bool:
        """
        Check if a statement is just 'pass'.
        """
        if isinstance(stmt, cst.SimpleStatementLine):
            if len(stmt.body) == 1 and isinstance(stmt.body[0], cst.Pass):
                return True
        return False
