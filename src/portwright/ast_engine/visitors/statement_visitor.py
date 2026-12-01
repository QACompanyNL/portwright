"""
Statement visitor for handling full statement removals and transformations.

Handles leave_SimpleStatementLine transformations for removing entire statements
that contain calls we want to eliminate, and leave_Assign for transforming
assignment targets.
"""

from collections.abc import Sequence

import libcst as cst

from ...reporting.models import UnconvertedPattern
from ..browser_options import (
    GUIDANCE as OPTIONS_GUIDANCE,
)
from ..browser_options import (
    code_of,
    dropped_snippet,
    is_browser_constructor,
    is_options_constructor,
    options_argument,
)
from ..cleanup_mappings import (
    should_remove_function_call,
    should_remove_method_call,
)
from ..element_tracking import dotted_name

# Guidance messages for unsupported patterns — mirrors RF UNSUPPORTED_KEYWORDS
_SWITCH_TO_GUIDANCE: dict[str, str | None] = {
    "frame": (
        "Use page.frame_locator(selector) to work inside frames. "
        "See: https://playwright.dev/python/docs/frames"
    ),
    "window": (
        "Use context.pages to access other tabs/windows, or page.wait_for_event('popup'). "
        "See: https://playwright.dev/python/docs/pages"
    ),
    "alert": (
        "Use page.on('dialog', handler) or page.expect_event('dialog') for alert/confirm/prompt. "
        "See: https://playwright.dev/python/docs/dialogs"
    ),
    "parent_frame": (
        "Use page.frame_locator() — Playwright frame navigation works differently. "
        "See: https://playwright.dev/python/docs/frames"
    ),
    "default_content": None,  # removed silently — already in OBJECT_METHODS_TO_REMOVE
}

_ALERT_GUIDANCE = (
    "Use page.on('dialog', handler) or page.expect_event('dialog') for alert/confirm/prompt. "
    "See: https://playwright.dev/python/docs/dialogs"
)

_COOKIE_GUIDANCE: dict[str, str] = {
    "add_cookie": "Use context.add_cookies([{...}]) — note the dict keys differ from Selenium.",
    "get_cookies": "Use context.cookies() to retrieve all cookies.",
    "get_cookie": "Use context.cookies() and filter by name.",
    "delete_all_cookies": "Use context.clear_cookies() to delete all cookies.",
    "delete_cookie": "Use context.clear_cookies(name=...) to delete a specific cookie.",
}

_MISC_DRIVER_GUIDANCE: dict[str, str] = {
    "execute_async_script": (
        "Use page.evaluate() with a Promise for async JS, or page.wait_for_function(). "
        "See: https://playwright.dev/python/docs/evaluating"
    ),
    "current_window_handle": (
        "Use page to refer to the current page/tab. "
        "See: https://playwright.dev/python/docs/pages"
    ),
    "window_handles": (
        "Use context.pages to get all open pages/tabs. "
        "See: https://playwright.dev/python/docs/pages"
    ),
    "get_window_size": (
        "Use page.viewport_size to read the current viewport dimensions. "
        "See: https://playwright.dev/python/docs/api/class-page#page-viewport-size"
    ),
    "fullscreen_window": (
        "Use context = browser.new_context(no_viewport=True) or page.set_viewport_size()"
        " — Playwright has no direct 'fullscreen' window call."
    ),
}


class StatementVisitor:
    """
    Visitor methods for handling statement-level transformations.

    This class handles:
    1. Removing entire statements when they contain calls that should be removed
    2. Adding TODO comments for unsupported patterns (switch_to.*, cookies)
    3. Consuming pending TODO comments from CallVisitor (execute_script etc.)
    4. Transforming assignment targets (self.driver → self.page)
    """

    def __init__(
        self,
        conversion_stats: dict[str, int],
        pending_todos: list[str] | None = None,
        unconverted_patterns: list[UnconvertedPattern] | None = None,
    ) -> None:
        self.conversion_stats = conversion_stats
        self.pending_todos: list[str] = (
            pending_todos if pending_todos is not None else []
        )
        self.unconverted_patterns: list[UnconvertedPattern] = (
            unconverted_patterns if unconverted_patterns is not None else []
        )
        #: Names holding a Selenium options object; set per file by the transformer
        self.options_names: set[str] = set()
        #: Option settings removed since the last browser setup, for its TODO
        self.dropped_options: list[str] = []
        # Set when a `driver`/`self.driver` binding was renamed to
        # `page`/`self.page` by a browser-init split or `with ... as driver`
        # rename — lets ResidueDetectorVisitor tell "driver passed as a
        # constructor arg" (broken, since its definition just vanished) from
        # "driver passed to WebDriverWait(...)" (a completely normal,
        # already-handled pattern in a file with no rename at all).
        self.driver_renamed_to_page = False

    def leave_SimpleStatementLine(
        self,
        original_node: cst.SimpleStatementLine,
        updated_node: cst.SimpleStatementLine,
    ) -> (
        cst.SimpleStatementLine
        | cst.RemovalSentinel
        | cst.FlattenSentinel[cst.BaseStatement]
    ):
        """
        Check if this simple statement line should be removed entirely, annotated,
        or split into multiple statements.
        """
        # Selenium options: the object and its configuration go, but what they
        # set is listed in a TODO on the browser setup, never dropped silently
        for stmt in original_node.body:
            if self._is_options_statement(stmt):
                self.conversion_stats["cleanups_applied"] += 1
                return cst.RemovalSentinel.REMOVE
        options_todo = self._options_todo(original_node.body)
        # `return o` from a helper that built the options: nothing to return in
        # Playwright, so the line stays and says why
        for stmt in original_node.body:
            if (
                isinstance(stmt, cst.Return)
                and stmt.value is not None
                and self._is_options_name(stmt.value)
                and self.dropped_options
            ):
                todo = self._consume_options_todo(None)
                comment = cst.EmptyLine(indent=True, comment=cst.Comment(todo))
                return updated_node.with_changes(
                    leading_lines=[*updated_node.leading_lines, comment]
                )

        # Check if this is a browser initialization that should be split
        for stmt in updated_node.body:
            if isinstance(stmt, cst.Assign):
                split_statements = self._try_split_browser_init(stmt)
                if split_statements is not None:
                    if options_todo is not None:
                        return self._with_leading_todo(split_statements, options_todo)
                    return split_statements
        if options_todo is not None:
            self.pending_todos.append(options_todo)

        # Check for all unsupported patterns — add TODO and keep
        for stmt in original_node.body:
            for checker in (
                self._get_switch_to_todo,
                self._get_alert_chain_todo,
                self._get_cookie_todo,
                self._get_misc_driver_call_todo,
                self._get_action_chains_todo,
                self._get_driver_attribute_todo,
            ):
                todo_msg = checker(stmt)
                if todo_msg is not None:
                    return self._annotate_with_todo(updated_node, todo_msg)

        # Check each statement in the line for removal
        for stmt in updated_node.body:
            if self._should_remove_statement(stmt):
                self.conversion_stats["cleanups_applied"] += 1
                return cst.RemovalSentinel.REMOVE

        # Consume any pending TODO comments queued by CallVisitor
        if self.pending_todos:
            todos = self.pending_todos.copy()
            self.pending_todos.clear()
            comment_lines = [
                cst.EmptyLine(indent=True, comment=cst.Comment(todo)) for todo in todos
            ]
            return updated_node.with_changes(
                leading_lines=[*updated_node.leading_lines, *comment_lines]
            )

        return updated_node

    def leave_Assign(
        self, original_node: cst.Assign, updated_node: cst.Assign
    ) -> cst.Assign:
        """
        Transform assignment targets from self.driver to self.page
        when the value is a Playwright browser initialization.

        Note: Browser initialization splitting is handled in leave_SimpleStatementLine
        to allow returning multiple statements.
        """
        # Check if we're assigning to self.driver (but NOT for browser init - that's handled elsewhere)
        for target in updated_node.targets:
            if isinstance(target.target, cst.Attribute):
                if (
                    isinstance(target.target.value, cst.Name)
                    and target.target.value.value == "self"
                    and target.target.attr.value == "driver"
                ):
                    # Check if the value is a Playwright initialization
                    if self._is_playwright_init(updated_node.value):
                        # This will be handled by _try_split_browser_init in leave_SimpleStatementLine
                        # Don't transform here
                        pass

        return updated_node

    def leave_With(self, original_node: cst.With, updated_node: cst.With) -> cst.With:
        """
        Rename `with webdriver.Chrome() as driver:` to `as page`.

        CallVisitor already rewrites webdriver.Chrome() into the Playwright
        browser-init chain, and every `driver.method()` call in the body gets
        rewritten to `page.method()` regardless of the bound name — so the
        `as driver` binding must be renamed to `as page` to match, or the body
        would reference an undefined name.
        """
        for original_item in original_node.items:
            call = original_item.item
            if is_browser_constructor(call):
                assert isinstance(call, cst.Call)
                todo = self.options_todo_for(call)
                if todo is not None:
                    updated_node = updated_node.with_changes(
                        leading_lines=[
                            *updated_node.leading_lines,
                            cst.EmptyLine(indent=True, comment=cst.Comment(todo)),
                        ]
                    )
        new_items = []
        changed = False
        for item in updated_node.items:
            if (
                self._is_playwright_init(item.item)
                and isinstance(item.asname, cst.AsName)
                and isinstance(item.asname.name, cst.Name)
                and item.asname.name.value == "driver"
            ):
                new_items.append(
                    item.with_changes(
                        asname=item.asname.with_changes(name=cst.Name("page"))
                    )
                )
                changed = True
                self.driver_renamed_to_page = True
            else:
                new_items.append(item)

        if not changed:
            return updated_node
        return updated_node.with_changes(items=new_items)

    # --- Unsupported pattern detection ---

    def _get_switch_to_todo(self, stmt: cst.BaseSmallStatement) -> str | None:
        """Return a TODO message if the statement is a switch_to.* call, else None."""
        if not isinstance(stmt, cst.Expr):
            return None
        call = stmt.value
        if not isinstance(call, cst.Call):
            return None
        func = call.func
        if not isinstance(func, cst.Attribute):
            return None
        submethod = func.attr.value  # frame, window, alert, default_content
        obj = func.value
        if not isinstance(obj, cst.Attribute) or obj.attr.value != "switch_to":
            return None
        guidance = _SWITCH_TO_GUIDANCE.get(submethod)
        if guidance is None:
            # default_content and unknown sub-methods are silently removed elsewhere
            return None
        return f"# TODO: [portwright] switch_to.{submethod}() — {guidance}"

    def _get_cookie_todo(self, stmt: cst.BaseSmallStatement) -> str | None:
        """Return a TODO message if the statement is a cookie method call, else None."""
        if not isinstance(stmt, cst.Expr):
            return None
        call = stmt.value
        if not isinstance(call, cst.Call):
            return None
        func = call.func
        if not isinstance(func, cst.Attribute):
            return None
        method = func.attr.value
        guidance = _COOKIE_GUIDANCE.get(method)
        if guidance is None:
            return None
        return f"# TODO: [portwright] {method}() — {guidance}"

    def _get_alert_chain_todo(self, stmt: cst.BaseSmallStatement) -> str | None:
        """Return a TODO for driver.switch_to.alert.accept()/dismiss()/send_keys() chains."""
        if not isinstance(stmt, cst.Expr):
            return None
        call = stmt.value
        if not isinstance(call, cst.Call):
            return None
        func = call.func
        if not isinstance(func, cst.Attribute):
            return None
        # Pattern: <anything>.switch_to.alert.<method>()
        # func.attr.value = method (accept, dismiss, send_keys, ...)
        # func.value = <anything>.switch_to.alert
        alert_attr = func.value
        if (
            not isinstance(alert_attr, cst.Attribute)
            or alert_attr.attr.value != "alert"
        ):
            return None
        switch_to_attr = alert_attr.value
        if (
            not isinstance(switch_to_attr, cst.Attribute)
            or switch_to_attr.attr.value != "switch_to"
        ):
            return None
        method = func.attr.value
        return f"# TODO: [portwright] switch_to.alert.{method}() — {_ALERT_GUIDANCE}"

    def _get_misc_driver_call_todo(self, stmt: cst.BaseSmallStatement) -> str | None:
        """Return a TODO for execute_async_script and driver attribute reads."""
        if not isinstance(stmt, cst.Expr):
            return None
        call = stmt.value
        if not isinstance(call, cst.Call):
            return None
        func = call.func
        if not isinstance(func, cst.Attribute):
            return None
        method = func.attr.value
        guidance = _MISC_DRIVER_GUIDANCE.get(method)
        if guidance is None:
            return None
        return f"# TODO: [portwright] {method}() — {guidance}"

    def _get_action_chains_todo(self, stmt: cst.BaseSmallStatement) -> str | None:
        """Return a TODO for ActionChains(driver).xxx().perform() chains."""
        if not isinstance(stmt, cst.Expr):
            return None
        expr = stmt.value
        if not isinstance(expr, cst.Call):
            return None
        if not self._call_chain_roots_at(expr, "ActionChains"):
            return None
        return (
            "# TODO: [portwright] ActionChains — use page.mouse / page.keyboard for low-level"
            " input, or locator.hover() / locator.drag_to() for element interactions. "
            "See: https://playwright.dev/python/docs/input"
        )

    def _get_driver_attribute_todo(self, stmt: cst.BaseSmallStatement) -> str | None:
        """Return a TODO when driver.current_window_handle or driver.window_handles is read."""
        # Detect in expression statements and assignment RHS
        expr: cst.BaseExpression | None = None
        if isinstance(stmt, cst.Expr):
            expr = stmt.value
        elif isinstance(stmt, cst.Assign):
            expr = stmt.value
        elif isinstance(stmt, cst.AnnAssign) and stmt.value is not None:
            expr = stmt.value
        if expr is None:
            return None
        attr_name = self._extract_driver_attribute(expr)
        if attr_name is None:
            return None
        guidance = _MISC_DRIVER_GUIDANCE.get(attr_name)
        if guidance is None:
            return None
        return f"# TODO: [portwright] driver.{attr_name} — {guidance}"

    def _extract_driver_attribute(self, expr: cst.BaseExpression) -> str | None:
        """Return the attribute name if expr is driver.ATTR or self.driver.ATTR, else None."""
        if not isinstance(expr, cst.Attribute):
            return None
        attr_name = expr.attr.value
        if attr_name not in _MISC_DRIVER_GUIDANCE:
            return None
        obj = expr.value
        # driver.attr or self.driver.attr
        if isinstance(obj, cst.Name) and obj.value == "driver":
            return attr_name
        if (
            isinstance(obj, cst.Attribute)
            and obj.attr.value == "driver"
            and isinstance(obj.value, cst.Name)
            and obj.value.value == "self"
        ):
            return attr_name
        return None

    def _call_chain_roots_at(self, expr: cst.BaseExpression, name: str) -> bool:
        """True if the call chain bottoms out at a call to `name(...)`."""
        if isinstance(expr, cst.Call):
            if isinstance(expr.func, cst.Name) and expr.func.value == name:
                return True
            return self._call_chain_roots_at(expr.func, name)
        if isinstance(expr, cst.Attribute):
            return self._call_chain_roots_at(expr.value, name)
        return False

    def _is_options_name(self, node: cst.BaseExpression) -> bool:
        name = dotted_name(node)
        if name is None:
            return False
        # `chrome_options` and the like, even when built outside this file
        return name in self.options_names or name.split(".")[-1].endswith("_options")

    def _is_options_statement(self, stmt: cst.BaseSmallStatement) -> bool:
        """`o = Options()` (removed), or a statement that configures `o` (removed
        and recorded for the browser setup's TODO)."""
        if isinstance(stmt, cst.Assign | cst.AnnAssign):
            value = stmt.value
            if value is not None and is_options_constructor(value):
                return True
            targets = (
                [t.target for t in stmt.targets]
                if isinstance(stmt, cst.Assign)
                else [stmt.target]
            )
            if any(
                isinstance(t, cst.Attribute) and self._is_options_name(t.value)
                for t in targets
            ):
                self.dropped_options.append(code_of(stmt))
                return True
            return False
        if (
            isinstance(stmt, cst.Expr)
            and isinstance(stmt.value, cst.Call)
            and isinstance(stmt.value.func, cst.Attribute)
            and self._is_options_name(stmt.value.func.value)
        ):
            self.dropped_options.append(code_of(stmt))
            return True
        return False

    def _options_todo(self, body: Sequence[cst.BaseSmallStatement]) -> str | None:
        """The TODO for a browser setup that drops options, if this is one."""
        for stmt in body:
            value = stmt.value if isinstance(stmt, cst.Assign | cst.Expr) else None
            if value is not None and is_browser_constructor(value):
                assert isinstance(value, cst.Call)
                return self.options_todo_for(value)
        return None

    def options_todo_for(self, call: cst.Call) -> str | None:
        """Consume the recorded settings into one TODO and pattern, if any were
        dropped or the call passes options the converter cannot see into."""
        argument = options_argument(call)
        if not self.dropped_options and argument is None:
            return None
        return self._consume_options_todo(code_of(argument.value) if argument else None)

    def _consume_options_todo(self, argument: str | None) -> str:
        """One TODO and pattern for the settings dropped so far (or the argument)."""
        snippet = dropped_snippet(self.dropped_options, argument)
        self.dropped_options.clear()
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="browser_options",
                code_snippet=snippet,
                suggested_fix=OPTIONS_GUIDANCE,
            )
        )
        return (
            f"# TODO: [portwright] Browser options not carried over: {snippet} — "
            f"{OPTIONS_GUIDANCE}"
        )

    @staticmethod
    def _with_leading_todo(
        split: cst.FlattenSentinel[cst.BaseStatement], todo: str
    ) -> cst.FlattenSentinel[cst.BaseStatement]:
        statements = list(split.nodes)
        first = statements[0]
        comment = cst.EmptyLine(indent=True, comment=cst.Comment(todo))
        if isinstance(first, cst.SimpleStatementLine):
            statements[0] = first.with_changes(
                leading_lines=[*first.leading_lines, comment]
            )
        return cst.FlattenSentinel(statements)

    def _annotate_with_todo(
        self, node: cst.SimpleStatementLine, todo_msg: str
    ) -> cst.SimpleStatementLine:
        """Prepend a TODO comment line to the statement."""
        comment_line = cst.EmptyLine(indent=True, comment=cst.Comment(todo_msg))
        # Every todo_msg from the checkers above follows "{code} — {guidance}"
        # (a single " — " separator); split so `snippet` carries the code
        # shape and `fix` carries the guidance, matching the RF engine's
        # unsupported_keyword contract instead of duplicating one string
        # into both fields.
        body = todo_msg.replace("# TODO: [portwright] ", "")
        code, _, guidance = body.partition(" — ")
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="unsupported_pattern",
                code_snippet=code.strip(),
                suggested_fix=guidance.strip() if guidance else code.strip(),
            )
        )
        return node.with_changes(leading_lines=[*node.leading_lines, comment_line])

    # --- Browser init splitting ---

    def _try_split_browser_init(
        self, assign: cst.Assign
    ) -> cst.FlattenSentinel[cst.BaseStatement] | None:
        """
        Try to split browser initialization into 3 statements.

        Transforms:
            self.driver = webdriver.Chrome(...)
        Into:
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch(headless=True)
            self.page = self.browser.new_page()

        Also handles the bare-name form (no `self.`):
            driver = webdriver.Chrome(...)
        Into:
            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()

        The bare-name form must rewrite the binding to `page`, not just the
        calls that use it — every other visitor rewrites `driver.method()` to
        `page.method()` unconditionally (see `_get_page_reference()`), so
        leaving the assignment target as `driver` would leave `page`
        undefined at every call site.

        Returns FlattenSentinel with 3 statements if this is a browser init, None otherwise.
        """
        if not len(assign.targets) == 1:
            return None

        target = assign.targets[0].target
        if isinstance(target, cst.Attribute):
            is_self_driver = (
                isinstance(target.value, cst.Name)
                and target.value.value == "self"
                and target.attr.value == "driver"
            )
            if not is_self_driver:
                return None
            prefix = "self."
        elif isinstance(target, cst.Name):
            if target.value != "driver":
                return None
            prefix = ""
        else:
            return None

        # Check if the value is a Playwright initialization
        if not self._is_playwright_init(assign.value):
            return None

        # Extract headless setting from the existing chain if present
        # For now, default to headless=True
        headless_value = "True"

        # Check if we can find headless in the call chain
        if isinstance(assign.value, cst.Call):
            headless_arg = self._find_headless_arg(assign.value)
            if headless_arg is not None:
                headless_value = headless_arg

        # The chain was already rewritten by CallVisitor's leave_Call (child
        # nodes transform before this leave_Assign runs), so it already
        # encodes the right browser — chromium/firefox/webkit — via the
        # attribute name right after `.start()`. Read it back instead of
        # assuming chromium, or Firefox/Safari instantiations regress.
        browser_type = self._find_browser_type_arg(assign.value)

        # Generate the 3 statements
        new_code = (
            f"{prefix}playwright = sync_playwright().start()\n"
            f"{prefix}browser = {prefix}playwright.{browser_type}.launch(headless={headless_value})\n"
            f"{prefix}page = {prefix}browser.new_page()"
        )

        # Parse and return as FlattenSentinel
        new_module = cst.parse_module(new_code)
        self.conversion_stats["actions_converted"] += 1  # Count as a conversion
        self.driver_renamed_to_page = True
        return cst.FlattenSentinel(new_module.body)

    def _find_browser_type_arg(self, node: cst.BaseExpression) -> str:
        """
        Recursively search the already-rewritten Playwright init chain
        (`sync_playwright().start().{browser_type}.launch(...).new_page()`)
        for the browser type CallVisitor selected. Defaults to "chromium" if
        not found, matching CallVisitor's own default.
        """
        if isinstance(node, cst.Attribute):
            if node.attr.value in ("chromium", "firefox", "webkit"):
                return node.attr.value
            return self._find_browser_type_arg(node.value)
        if isinstance(node, cst.Call):
            return self._find_browser_type_arg(node.func)
        return "chromium"

    def _find_headless_arg(self, node: cst.BaseExpression) -> str | None:
        """
        Recursively search for headless argument in the call chain.
        Returns the string representation of the value (e.g., "True", "False").
        """
        if isinstance(node, cst.Call):
            # Check args for headless=...
            for arg in node.args:
                if arg.keyword and arg.keyword.value == "headless":
                    # Extract the value
                    if isinstance(arg.value, cst.Name):
                        return arg.value.value  # "True" or "False"
                    elif isinstance(arg.value, cst.Integer):
                        return arg.value.value

            # Recurse into the function being called
            if isinstance(node.func, (cst.Call, cst.Attribute)):
                result = self._find_headless_arg(node.func)
                if result is not None:
                    return result

        elif isinstance(node, cst.Attribute):
            # Recurse into the value
            return self._find_headless_arg(node.value)

        return None

    def _is_playwright_init(self, value: cst.BaseExpression) -> bool:
        """Check if the value is a Playwright browser initialization."""

        def find_sync_playwright(node: cst.BaseExpression) -> bool:
            """Recursively search for sync_playwright in the call chain."""
            if isinstance(node, cst.Call):
                if (
                    isinstance(node.func, cst.Name)
                    and node.func.value == "sync_playwright"
                ):
                    return True
                return find_sync_playwright(node.func)
            elif isinstance(node, cst.Attribute):
                return find_sync_playwright(node.value)
            return False

        return find_sync_playwright(value)

    def _should_remove_statement(self, stmt: cst.BaseSmallStatement) -> bool:
        """Check if a statement should be removed."""

        # Case 1: Expression statement (standalone call like self.driver.quit())
        if isinstance(stmt, cst.Expr):
            return self._should_remove_expression(stmt.value)

        # Case 2: Assignment statement (variable = call like service = Service(...))
        if isinstance(stmt, cst.Assign):
            return self._should_remove_assignment(stmt)

        # Case 3: Annotated assignment (var: Type = value)
        if isinstance(stmt, cst.AnnAssign):
            if stmt.value is not None:
                return self._should_remove_expression(stmt.value)

        return False

    def _should_remove_expression(self, expr: cst.BaseExpression) -> bool:
        """Check if an expression (call) should be removed."""

        # Direct function call: time.sleep(), Service(), etc.
        if isinstance(expr, cst.Call):
            return self._should_remove_call(expr)

        return False

    def _should_remove_call(self, call: cst.Call) -> bool:
        """Check if a call should result in statement removal."""

        # Case 1: Object.method() like time.sleep() or self.driver.quit()
        if isinstance(call.func, cst.Attribute):
            method_name = call.func.attr.value

            # Check if method should be removed
            if should_remove_method_call(method_name):
                return True

            # Check for module.function pattern like time.sleep
            if isinstance(call.func.value, cst.Name):
                obj_name = call.func.value.value
                func_name = f"{obj_name}.{method_name}"

                if should_remove_function_call(func_name):
                    return True

            # Check for self.driver.method() or driver.method() pattern
            if method_name in (
                "quit",
                "implicitly_wait",
                "maximize_window",
                "minimize_window",
            ):
                return True

        # Case 2: Direct function call like Service(), ChromeDriverManager()
        if isinstance(call.func, cst.Name):
            func_name = call.func.value
            if func_name in (
                "Service",
                "ChromeDriverManager",
                "GeckoDriverManager",
                "Options",
            ):
                return True

        return False

    def _should_remove_assignment(self, assign: cst.Assign) -> bool:
        """Check if an assignment should be removed based on the value being assigned."""

        # Check if the value being assigned is a call we want to remove
        if isinstance(assign.value, cst.Call):
            call = assign.value

            # Check for Service(...), Options(), ChromeDriverManager()
            if isinstance(call.func, cst.Name):
                func_name = call.func.value
                if func_name in (
                    "Service",
                    "ChromeDriverManager",
                    "GeckoDriverManager",
                    "Options",
                ):
                    return True

            # Check for module.function() patterns
            if isinstance(call.func, cst.Attribute):
                if isinstance(call.func.value, cst.Name):
                    func_name = call.func.attr.value

                    # ChromeDriverManager().install() - nested call
                    if func_name == "install":
                        return True

        return False
