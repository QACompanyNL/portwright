"""
Residue detector — a final catch-all pass over the fully-converted tree.

Not every dynamic Selenium pattern is worth chasing with a dedicated AST
rule (star-unpacked locator tuples, module-aliased imports, custom driver
wrapper classes). Instead of trying to convert every possible shape, this
pass runs after all other conversion passes and flags the handful of
unambiguous signals that a statement still references Selenium — restoring
the mapped-or-TODO guarantee cheaply instead of letting residue pass
through silently.
"""

import libcst as cst

from ...reporting.models import UnconvertedPattern

_TODO_PREFIX = "# TODO: [portwright] Unconverted Selenium reference — "


def _dotted_name(node: cst.BaseExpression) -> str:
    """Render a Name/Attribute chain like `selenium.webdriver.support.ui` as a string."""
    if isinstance(node, cst.Name):
        return node.value
    if isinstance(node, cst.Attribute):
        return f"{_dotted_name(node.value)}.{node.attr.value}"
    return ""


def _is_driver_value(node: cst.BaseExpression) -> bool:
    """
    True for a bare `driver` or `self.driver` expression — the only two
    shapes this tool's browser-init conversion renames at their *definition*
    site (to `page`/`self.page`). Any other read of that same identifier
    (passed to a constructor, reassigned to another name, etc.) is left
    untouched by every other pass, so it now points at nothing.
    """
    if isinstance(node, cst.Name) and node.value == "driver":
        return True
    return (
        isinstance(node, cst.Attribute)
        and isinstance(node.value, cst.Name)
        and node.value.value == "self"
        and node.attr.value == "driver"
    )


class ResidueDetectorVisitor(cst.CSTTransformer):
    """
    Flags statements that still reference Selenium after all other passes
    have run. Does not attempt to convert anything — annotation only.
    """

    def __init__(self, driver_was_renamed: bool = False) -> None:
        super().__init__()
        self.unconverted_patterns: list[UnconvertedPattern] = []
        # Only meaningful if this file actually renamed a driver/self.driver
        # binding to page/self.page (see StatementVisitor.driver_renamed_to_page).
        # Without this guard, any ordinary `WebDriverWait(driver, 10)` or
        # `ActionChains(driver)` call — completely normal, already-handled
        # Selenium idioms — would be misreported as broken residue in files
        # that never touched a browser-init line at all.
        self._driver_was_renamed = driver_was_renamed

    def leave_SimpleStatementLine(
        self,
        original_node: cst.SimpleStatementLine,
        updated_node: cst.SimpleStatementLine,
    ) -> cst.SimpleStatementLine:
        reason = None
        for stmt in updated_node.body:
            reason = self._find_residue(stmt)
            if reason is not None:
                break

        if reason is None:
            return updated_node

        todo_msg = f"{_TODO_PREFIX}{reason}"
        comment_line = cst.EmptyLine(indent=True, comment=cst.Comment(todo_msg))
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="selenium_residue",
                code_snippet=reason,
                suggested_fix=(
                    "This statement still references Selenium after conversion "
                    "and needs to be converted to Playwright manually."
                ),
            )
        )
        return updated_node.with_changes(
            leading_lines=[*updated_node.leading_lines, comment_line]
        )

    def _find_residue(self, node: cst.CSTNode) -> str | None:
        """Recursively search node and its descendants for Selenium residue."""
        if isinstance(node, cst.Import):
            for alias in node.names:
                name = _dotted_name(alias.name)
                if name.startswith("selenium"):
                    return f"import {name} — plain 'import x' statements aren't converted, only 'from x import y'"

        if isinstance(node, cst.ImportFrom) and node.module is not None:
            name = _dotted_name(node.module)
            if name.startswith("selenium"):
                return f"from {name} import ... left unconverted"

        if isinstance(node, cst.Attribute):
            # Matches both the bare `By.ID` and module-aliased chains like
            # `by.By.CSS_SELECTOR` (the receiver's dotted name ends in `.By`
            # or is exactly `By`) — the middle segment is what's guaranteed
            # to be the Selenium `By` class regardless of import alias.
            receiver_name = _dotted_name(node.value)
            if receiver_name == "By" or receiver_name.endswith(".By"):
                return (
                    f"By.{node.attr.value} locator constant used outside a directly-recognized "
                    'find_element(By.X, "value") call — convert to a Playwright selector string manually'
                )

        if isinstance(node, cst.Call) and isinstance(node.func, cst.Attribute):
            if node.func.attr.value in ("find_element", "find_elements"):
                return (
                    f"{node.func.attr.value}(...) call not recognized by the automatic locator "
                    "converter (e.g. star-unpacked args, dynamic locator) — convert to "
                    "page.locator(...) manually"
                )

        if (
            self._driver_was_renamed
            and isinstance(node, cst.Arg)
            and _is_driver_value(node.value)
        ):
            name = "self.driver" if isinstance(node.value, cst.Attribute) else "driver"
            return (
                f"{name} passed as an argument here — its definition was renamed to "
                f"{'self.page' if name == 'self.driver' else 'page'} by the browser-init "
                "conversion, so this reference now points at nothing; update the receiver "
                "to expect a Playwright Page manually"
            )

        if (
            self._driver_was_renamed
            and isinstance(node, cst.Assign)
            and _is_driver_value(node.value)
        ):
            name = "self.driver" if isinstance(node.value, cst.Attribute) else "driver"
            return (
                f"{name} assigned to another variable here — its definition was renamed to "
                f"{'self.page' if name == 'self.driver' else 'page'} by the browser-init "
                "conversion; update this reference manually"
            )

        for child in node.children:
            found = self._find_residue(child)
            if found is not None:
                return found

        return None
