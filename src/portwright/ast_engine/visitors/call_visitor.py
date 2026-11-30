"""
Call visitor for transforming function and method calls.

Handles leave_Call node transformations including locators, actions, and browser setup.
"""

from collections.abc import Sequence

import libcst as cst

from ...reporting.models import UnconvertedPattern
from ..cleanup_mappings import (
    get_playwright_class_instantiation,
    should_remove_function_call,
    should_remove_method_call,
)
from ..key_mappings import convert_key_name
from ..locator_mappings import (
    convert_by_locator_to_playwright_selector,
    get_playwright_method_for_selenium_method,
    should_remove_method,
)
from ..wait_condition_mappings import (
    EC_ALL_LOCATOR_FUNCTIONS,
    EC_HIDDEN_LOCATOR_FUNCTIONS,
    EC_SINGLE_LOCATOR_FUNCTIONS,
)


def _page_ref_for_driver_expr(
    driver_expr: cst.BaseExpression | None,
) -> cst.BaseExpression:
    """
    Determine the correct page reference for a driver expression.

    If the expression is self.driver, returns self.page
    If the expression is bare driver, returns page
    Otherwise defaults to page.
    """
    if isinstance(driver_expr, cst.Attribute):
        if (
            isinstance(driver_expr.value, cst.Name)
            and driver_expr.value.value == "self"
            and driver_expr.attr.value == "driver"
        ):
            return cst.Attribute(value=cst.Name("self"), attr=cst.Name("page"))

    if isinstance(driver_expr, cst.Name) and driver_expr.value == "driver":
        return cst.Name("page")

    return cst.Name("page")


def _is_driver_reference(expr: cst.BaseExpression) -> bool:
    """
    Check whether expr is `driver` or `self.driver` — the only receivers this
    tool treats as the Selenium WebDriver instance.

    Driver-level method names (get, close, back, refresh, forward,
    execute_script, save_screenshot, ...) collide with common method names on
    unrelated objects (dict.get(), file.close(), config.get(), ...). Without
    this check, any call to one of those names anywhere in the file gets
    silently rewritten into a Playwright call regardless of what it's
    actually called on — confidently wrong output, not just unconverted.
    """
    if isinstance(expr, cst.Name) and expr.value == "driver":
        return True
    if (
        isinstance(expr, cst.Attribute)
        and isinstance(expr.value, cst.Name)
        and expr.value.value == "self"
        and expr.attr.value == "driver"
    ):
        return True
    return False


def _get_page_reference(node: cst.Call) -> cst.BaseExpression:
    """
    Determine the correct page reference based on the original driver reference.

    If the original call used self.driver, returns self.page
    If the original call used driver, returns page
    """
    if not isinstance(node.func, cst.Attribute):
        return cst.Name("page")

    # node.func.value is the object the method is called on (e.g., self.driver)
    return _page_ref_for_driver_expr(node.func.value)


def _quote_selector(selector: str) -> str:
    """
    Pick a quote style that avoids escaping issues.

    Use double quotes if the selector contains single quotes (e.g. XPath with
    attribute values); otherwise use single quotes (avoids escaping issues
    with attribute selectors like [name="custname"]).
    """
    if "'" in selector:
        return f'"{selector}"'
    return f"'{selector}'"


class CallVisitor:
    """
    Visitor methods for handling call transformations.

    This class contains all logic for converting Selenium method calls
    to their Playwright equivalents.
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

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        """Transform function calls (locators, actions, etc.)."""

        # NOTE: Statement removal is now handled by StatementVisitor.
        # We only TRANSFORM calls here, not remove them.

        # Handle WebDriverWait(driver, N).until(EC.condition(...)) → locator / wait_for
        if self._is_wait_until_call(updated_node):
            return self._transform_wait_until_call(updated_node)

        # Handle element.fill(Keys.SOMETHING) → element.press("Key")
        # AttributeVisitor renames send_keys→fill before we see the call, so match "fill"
        if self._is_fill_with_keys_call(updated_node):
            return self._transform_fill_with_keys_call(updated_node)

        # Handle Select(...).select_by_*(v) / .deselect_all() → locator.select_option(...)
        if self._is_select_dropdown_call(updated_node):
            return self._transform_select_dropdown_call(updated_node)

        # Handle Select(...).deselect_by_*() — no direct Playwright equivalent
        if self._is_unmappable_select_call(updated_node):
            return self._transform_unmappable_select_call(updated_node)

        # Handle driver.execute_script(...) → page.evaluate(...)
        if self._is_execute_script_call(updated_node):
            return self._transform_execute_script_call(updated_node)

        # Handle driver.save_screenshot(...) → page.screenshot(path=...)
        if self._is_screenshot_call(updated_node):
            return self._transform_screenshot_call(updated_node)

        # Handle driver.find_element(By.ID, "value") → page.locator("#value")
        if self._is_find_element_call(updated_node):
            transformed = self._transform_find_element_call(updated_node)
            return transformed if isinstance(transformed, cst.Call) else updated_node

        # Handle element method calls like send_keys, click, etc.
        if self._is_element_method_call(updated_node):
            transformed = self._transform_element_method_call(updated_node)
            return transformed if isinstance(transformed, cst.Call) else updated_node

        # Handle driver method calls like get(), quit(), etc.
        if self._is_driver_method_call(updated_node):
            transformed = self._transform_driver_method_call(updated_node)
            return transformed if isinstance(transformed, cst.Call) else updated_node

        # Handle class instantiations (webdriver.Chrome() → sync_playwright().chromium.launch())
        if self._is_webdriver_instantiation(updated_node):
            return self._transform_webdriver_instantiation(updated_node)

        return updated_node

    # Check methods

    def _should_remove_function_call(self, node: cst.Call) -> bool:
        """Check if this function call should be removed entirely."""
        if isinstance(node.func, cst.Attribute):
            # For calls like time.sleep(), object.method()
            if isinstance(node.func.value, cst.Name):
                function_name = f"{node.func.value.value}.{node.func.attr.value}"
                return should_remove_function_call(function_name)
            method_name = node.func.attr.value
            return should_remove_method_call(method_name)
        elif isinstance(node.func, cst.Name):
            # For direct function calls
            function_name = node.func.value
            return should_remove_function_call(function_name)
        return False

    def _is_select_dropdown_call(self, node: cst.Call) -> bool:
        """Check for Select(locator).select_by_*() or .deselect_all() pattern."""
        if not isinstance(node.func, cst.Attribute):
            return False
        method = node.func.attr.value
        if method not in (
            "select_by_value",
            "select_by_visible_text",
            "select_by_index",
            "deselect_all",
        ):
            return False
        return self._is_select_call(node.func.value)

    def _is_unmappable_select_call(self, node: cst.Call) -> bool:
        """Check for Select(locator).deselect_by_*() — no direct Playwright equivalent."""
        if not isinstance(node.func, cst.Attribute):
            return False
        method = node.func.attr.value
        if method not in (
            "deselect_by_value",
            "deselect_by_visible_text",
            "deselect_by_index",
        ):
            return False
        return self._is_select_call(node.func.value)

    def _is_select_call(self, obj: cst.BaseExpression) -> bool:
        """Check if an expression is a Select(...) call."""
        if not isinstance(obj, cst.Call):
            return False
        if not isinstance(obj.func, cst.Name):
            return False
        return obj.func.value == "Select"

    def _is_wait_until_call(self, node: cst.Call) -> bool:
        """Check for WebDriverWait(driver, N).until(...) / .until_not(...) pattern."""
        if not isinstance(node.func, cst.Attribute):
            return False
        if node.func.attr.value not in ("until", "until_not"):
            return False
        inner = node.func.value
        if not isinstance(inner, cst.Call):
            return False
        if not isinstance(inner.func, cst.Name):
            return False
        return inner.func.value == "WebDriverWait"

    def _is_execute_script_call(self, node: cst.Call) -> bool:
        """Check if this is driver.execute_script(...)."""
        if not isinstance(node.func, cst.Attribute):
            return False
        if not _is_driver_reference(node.func.value):
            return False
        return node.func.attr.value == "execute_script"

    def _is_screenshot_call(self, node: cst.Call) -> bool:
        """Check if this is a screenshot-related driver call."""
        if not isinstance(node.func, cst.Attribute):
            return False
        if not _is_driver_reference(node.func.value):
            return False
        return node.func.attr.value in (
            "save_screenshot",
            "get_screenshot_as_file",
            "get_screenshot_as_png",
            "get_screenshot_as_base64",
        )

    def _is_find_element_call(self, node: cst.Call) -> bool:
        """Check if this is a find_element or find_elements call."""
        if isinstance(node.func, cst.Attribute):
            method_name = node.func.attr.value
            return method_name in ["find_element", "find_elements"]
        return False

    def _is_element_method_call(self, node: cst.Call) -> bool:
        """Check if this is an element method call (send_keys, click, etc.)."""
        if isinstance(node.func, cst.Attribute):
            method_name = node.func.attr.value
            # send_keys with Keys.* is handled specially
            if method_name == "send_keys" and self._is_keys_only_arg(node):
                return True
            return (
                get_playwright_method_for_selenium_method(method_name, "element")
                is not None
            )
        return False

    def _is_driver_method_call(self, node: cst.Call) -> bool:
        """Check if this is a driver method call (get, quit, etc.)."""
        if not isinstance(node.func, cst.Attribute):
            return False
        if not _is_driver_reference(node.func.value):
            return False
        method_name = node.func.attr.value
        # Check if it's a known driver method
        return get_playwright_method_for_selenium_method(
            method_name, "driver"
        ) is not None or should_remove_method(method_name)

    def _is_webdriver_instantiation(self, node: cst.Call) -> bool:
        """Check if this is a webdriver class instantiation."""
        if isinstance(node.func, cst.Attribute):
            if (
                isinstance(node.func.value, cst.Name)
                and node.func.value.value == "webdriver"
            ):
                return True
        return False

    def _is_get_attribute_value_call(self, node: cst.Call) -> bool:
        """Check if this is a get_attribute("value") call."""
        if len(node.args) != 1:
            return False

        arg = node.args[0]
        # Check if the argument is the string "value"
        if isinstance(arg.value, cst.SimpleString):
            # Remove quotes and check
            value = arg.value.value.strip('"').strip("'")
            return value == "value"

        return False

    def _is_keys_only_arg(self, node: cst.Call) -> bool:
        """Check if the call has a single Keys.SOMETHING argument."""
        if len(node.args) != 1:
            return False
        arg = node.args[0].value
        if not isinstance(arg, cst.Attribute):
            return False
        if not isinstance(arg.value, cst.Name):
            return False
        return arg.value.value == "Keys"

    def _is_fill_with_keys_call(self, node: cst.Call) -> bool:
        """Check for element.fill(Keys.SOMETHING) — AttributeVisitor already renamed send_keys→fill."""
        if not isinstance(node.func, cst.Attribute):
            return False
        if node.func.attr.value != "fill":
            return False
        return self._is_keys_only_arg(node)

    # Transform methods

    def _transform_fill_with_keys_call(self, node: cst.Call) -> cst.Call:
        """Transform element.fill(Keys.RETURN) → element.press("Enter")."""
        key_attr = node.args[0].value
        if not isinstance(key_attr, cst.Attribute):
            return node
        playwright_key = convert_key_name(key_attr.attr.value)
        if not playwright_key:
            return node
        new_func = node.func.with_changes(attr=cst.Name("press"))
        new_arg = cst.Arg(cst.SimpleString(f'"{playwright_key}"'))
        self.conversion_stats["actions_converted"] += 1
        return node.with_changes(func=new_func, args=[new_arg])

    def _transform_select_dropdown_call(self, node: cst.Call) -> cst.Call:
        """Transform Select(locator).select_by_*(v) / .deselect_all() → locator.select_option(...)."""
        if not isinstance(node.func, cst.Attribute):
            return node

        method = node.func.attr.value
        select_call = node.func.value  # The Select(...) call
        if not isinstance(select_call, cst.Call) or not select_call.args:
            return node

        # The locator is the first argument to Select(...)
        locator = select_call.args[0].value
        new_func = cst.Attribute(value=locator, attr=cst.Name("select_option"))

        if method == "deselect_all":
            # deselect_all() → select_option([]) clears the selection
            new_args = [cst.Arg(cst.List([]))]
            self.conversion_stats["actions_converted"] += 1
            return node.with_changes(func=new_func, args=new_args)

        # Map to select_option keyword argument
        if method == "select_by_value":
            keyword = "value"
        elif method == "select_by_visible_text":
            keyword = "label"
        elif method == "select_by_index":
            keyword = "index"
        else:
            return node

        new_args = []
        if node.args:
            new_args = [cst.Arg(keyword=cst.Name(keyword), value=node.args[0].value)]

        self.conversion_stats["actions_converted"] += 1
        return node.with_changes(func=new_func, args=new_args)

    def _transform_unmappable_select_call(self, node: cst.Call) -> cst.Call:
        """Flag Select(...).deselect_by_*() — Playwright has no incremental deselect API."""
        if not isinstance(node.func, cst.Attribute):
            return node
        method = node.func.attr.value
        guidance = (
            "Playwright's select_option() replaces the entire selection — there is no"
            " incremental deselect. Re-call select_option() with the full desired set"
            " of remaining values, or select_option([]) to clear everything."
        )
        todo_msg = f"# TODO: [portwright] Select(...).{method}(...) — {guidance}"
        self.pending_todos.append(todo_msg)
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="select_deselect",
                code_snippet=f"Select(...).{method}(...)",
                suggested_fix=guidance,
            )
        )
        return node

    def _transform_wait_until_call(self, node: cst.Call) -> cst.Call:
        """
        Transform WebDriverWait(driver, N).until(EC.condition(...)) into the
        equivalent Playwright locator/wait, since Playwright auto-waits on
        locator actions. Falls back to a TODO for unrecognized conditions.
        """
        assert isinstance(node.func, cst.Attribute)
        until_method = node.func.attr.value  # "until" or "until_not"
        wait_call = node.func.value
        assert isinstance(wait_call, cst.Call)

        driver_expr = wait_call.args[0].value if wait_call.args else None
        page_ref = _page_ref_for_driver_expr(driver_expr)

        condition_expr = node.args[0].value if node.args else None
        condition_name, selector = self._parse_ec_condition(condition_expr)

        if selector is not None:
            if (
                until_method == "until"
                and condition_name in EC_SINGLE_LOCATOR_FUNCTIONS
            ):
                self.conversion_stats["actions_converted"] += 1
                return self._build_locator_call(page_ref, selector)

            if until_method == "until" and condition_name in EC_ALL_LOCATOR_FUNCTIONS:
                self.conversion_stats["actions_converted"] += 1
                locator_call = self._build_locator_call(page_ref, selector)
                return cst.Call(
                    func=cst.Attribute(value=locator_call, attr=cst.Name("all")),
                    args=[],
                )

            if (
                until_method == "until"
                and condition_name in EC_HIDDEN_LOCATOR_FUNCTIONS
            ):
                self.conversion_stats["actions_converted"] += 1
                locator_call = self._build_locator_call(page_ref, selector)
                return self._build_wait_for_call(locator_call, "hidden")

            if (
                until_method == "until_not"
                and condition_name in EC_SINGLE_LOCATOR_FUNCTIONS
            ):
                self.conversion_stats["actions_converted"] += 1
                locator_call = self._build_locator_call(page_ref, selector)
                return self._build_wait_for_call(locator_call, "detached")

        # Unrecognized condition — flag for manual review, leave the call as-is
        display_name = condition_name or "<unknown condition>"
        guidance = (
            "No automatic mapping for this wait condition. Playwright auto-waits on"
            " locator actions; consider expect(locator).to_be_visible()/to_have_text()"
            " etc., or page.wait_for_function() for custom conditions."
        )
        todo_msg = (
            f"# TODO: [portwright] WebDriverWait(...).{until_method}(EC.{display_name}(...))"
            f" — {guidance}"
        )
        self.pending_todos.append(todo_msg)
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="webdriverwait_condition",
                code_snippet=f"EC.{display_name}(...)",
                suggested_fix=guidance,
            )
        )
        return node

    def _parse_ec_condition(
        self, condition_expr: cst.BaseExpression | None
    ) -> tuple[str | None, str | None]:
        """
        Parse an expected_conditions call, e.g. EC.presence_of_element_located((By.ID, "x")).

        Returns (condition_name, playwright_selector). Either may be None if the
        expression doesn't match the recognized EC(...)((By.X, "value")) shape.
        """
        if not isinstance(condition_expr, cst.Call):
            return None, None
        if not isinstance(condition_expr.func, cst.Attribute):
            return None, None
        ec_obj = condition_expr.func.value
        if not (
            isinstance(ec_obj, cst.Name)
            and ec_obj.value in ("EC", "expected_conditions")
        ):
            return None, None

        condition_name = condition_expr.func.attr.value

        if not condition_expr.args:
            return condition_name, None
        tuple_arg = condition_expr.args[0].value
        if not isinstance(tuple_arg, cst.Tuple) or len(tuple_arg.elements) != 2:
            return condition_name, None

        by_expr = tuple_arg.elements[0].value
        value_expr = tuple_arg.elements[1].value
        if not isinstance(by_expr, cst.Attribute):
            return condition_name, None
        if not (isinstance(by_expr.value, cst.Name) and by_expr.value.value == "By"):
            return condition_name, None
        if not isinstance(value_expr, cst.SimpleString):
            return condition_name, None

        strategy = f"By.{by_expr.attr.value}"
        locator_value = value_expr.value[1:-1]
        selector = convert_by_locator_to_playwright_selector(strategy, locator_value)
        return condition_name, selector

    def _build_locator_call(
        self, page_ref: cst.BaseExpression, selector: str
    ) -> cst.Call:
        """Build page.locator('selector')."""
        return cst.Call(
            func=cst.Attribute(value=page_ref, attr=cst.Name("locator")),
            args=[cst.Arg(cst.SimpleString(_quote_selector(selector)))],
        )

    def _build_wait_for_call(self, locator_call: cst.Call, state: str) -> cst.Call:
        """Build locator.wait_for(state='...')."""
        return cst.Call(
            func=cst.Attribute(value=locator_call, attr=cst.Name("wait_for")),
            args=[
                cst.Arg(keyword=cst.Name("state"), value=cst.SimpleString(f'"{state}"'))
            ],
        )

    def _transform_execute_script_call(self, node: cst.Call) -> cst.Call:
        """Transform driver.execute_script(script) → page.evaluate(() => ...)."""
        if not isinstance(node.func, cst.Attribute):
            return node

        page_ref = _get_page_reference(node)
        new_func = cst.Attribute(value=page_ref, attr=cst.Name("evaluate"))

        # Transform the script argument
        new_args = list(node.args)
        if node.args:
            script_arg = node.args[0]
            if isinstance(script_arg.value, cst.SimpleString):
                raw = script_arg.value.value
                quote_char = raw[0]
                script_body = raw[1:-1]
                if script_body.startswith("return "):
                    # "return document.title" → "() => document.title"
                    expr = script_body[len("return ") :]
                    new_script = f"{quote_char}() => {expr}{quote_char}"
                else:
                    new_script = f"{quote_char}() => {{ {script_body} }}{quote_char}"
                new_args = [script_arg.with_changes(value=cst.SimpleString(new_script))]

        todo_msg = (
            "# TODO: [portwright] Verify execute_script conversion — complex JS with"
            " ARGUMENTS or multiple return statements needs manual review"
        )
        self.pending_todos.append(todo_msg)
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="execute_script",
                code_snippet="execute_script(...)",
                suggested_fix=todo_msg.replace("# TODO: [portwright] ", ""),
            )
        )
        self.conversion_stats["actions_converted"] += 1
        return node.with_changes(func=new_func, args=new_args)

    def _transform_screenshot_call(self, node: cst.Call) -> cst.Call:
        """Transform driver.save_screenshot(path) → page.screenshot(path=path)."""
        page_ref = _get_page_reference(node)
        new_func = cst.Attribute(value=page_ref, attr=cst.Name("screenshot"))

        new_args: list[cst.Arg] = []
        if node.args:
            path_val = node.args[0].value
            new_args = [cst.Arg(keyword=cst.Name("path"), value=path_val)]

        self.conversion_stats["actions_converted"] += 1
        return node.with_changes(func=new_func, args=new_args)

    def _transform_find_element_call(self, node: cst.Call) -> cst.Call:
        """Transform driver.find_element(By.ID, "value") to page.locator("#value")."""

        # Extract the arguments: find_element(By.STRATEGY, "value")
        if len(node.args) < 2:
            return node  # Invalid call, leave unchanged

        # Get the By strategy (first argument)
        by_strategy_arg = node.args[0]
        if not isinstance(by_strategy_arg.value, cst.Attribute):
            return node  # Not a By.STRATEGY pattern

        # Extract By.ID, By.NAME, etc.
        by_obj = by_strategy_arg.value.value  # Should be "By"
        strategy = by_strategy_arg.value.attr.value  # Should be "ID", "NAME", etc.

        if not (isinstance(by_obj, cst.Name) and by_obj.value == "By"):
            return node  # Not a By locator

        # Get the locator value (second argument)
        locator_value_arg = node.args[1]
        if not isinstance(locator_value_arg.value, cst.SimpleString):
            return node  # Value is not a simple string

        # Extract the string value (remove quotes)
        locator_value = locator_value_arg.value.value[1:-1]  # Remove quotes

        # Convert to Playwright selector
        by_strategy = f"By.{strategy}"
        playwright_selector = convert_by_locator_to_playwright_selector(
            by_strategy, locator_value
        )

        # Build new call: page.locator("selector") or self.page.locator("selector")
        page_ref = _get_page_reference(node)
        new_func = cst.Attribute(
            value=page_ref,
            attr=cst.Name("locator"),
        )

        selector_string = _quote_selector(playwright_selector)
        new_args = [cst.Arg(cst.SimpleString(selector_string))]

        # Handle find_elements vs find_element
        if (
            isinstance(node.func, cst.Attribute)
            and node.func.attr.value == "find_elements"
        ):
            # find_elements becomes page.locator().all()
            locator_call = cst.Call(func=new_func, args=new_args)
            new_call = cst.Call(
                func=cst.Attribute(value=locator_call, attr=cst.Name("all")), args=[]
            )
        else:
            # find_element becomes page.locator()
            new_call = cst.Call(func=new_func, args=new_args)

        self.conversion_stats["locators_converted"] += 1
        return new_call

    def _transform_element_method_call(self, node: cst.Call) -> cst.Call:
        """Transform element method calls like send_keys, click, etc."""

        if not isinstance(node.func, cst.Attribute):
            return node

        method_name = node.func.attr.value

        # Special case: send_keys(Keys.SOMETHING) → press("Key")
        if method_name == "send_keys" and self._is_keys_only_arg(node):
            key_attr = node.args[0].value
            if isinstance(key_attr, cst.Attribute):
                playwright_key = convert_key_name(key_attr.attr.value)
                if playwright_key:
                    new_func = node.func.with_changes(attr=cst.Name("press"))
                    new_arg = cst.Arg(cst.SimpleString(f'"{playwright_key}"'))
                    self.conversion_stats["actions_converted"] += 1
                    return node.with_changes(func=new_func, args=[new_arg])

        # Special case: get_attribute("value") → input_value()
        if method_name == "get_attribute" and self._is_get_attribute_value_call(node):
            # Transform to input_value() with no arguments
            new_func = node.func.with_changes(attr=cst.Name("input_value"))
            new_call = node.with_changes(func=new_func, args=[])
            self.conversion_stats["actions_converted"] += 1
            return new_call

        playwright_method = get_playwright_method_for_selenium_method(
            method_name, "element"
        )

        if playwright_method is None:
            # Method not in mapping - leave unchanged (StatementVisitor handles removal)
            return node

        # Replace the method name
        new_func = node.func.with_changes(attr=cst.Name(playwright_method))
        new_call = node.with_changes(func=new_func)

        self.conversion_stats["actions_converted"] += 1
        return new_call

    def _transform_driver_method_call(self, node: cst.Call) -> cst.Call:
        """Transform driver method calls like get(), quit(), etc."""

        if not isinstance(node.func, cst.Attribute):
            return node

        method_name = node.func.attr.value

        # Check if method should be removed - leave unchanged (StatementVisitor handles removal)
        if should_remove_method(method_name):
            return node

        playwright_method = get_playwright_method_for_selenium_method(
            method_name, "driver"
        )

        if playwright_method is None:
            return node  # Unknown method, leave unchanged

        # Change driver.method() to page.method() (preserving self. if present)
        page_ref = _get_page_reference(node)
        new_func = cst.Attribute(
            value=page_ref,
            attr=cst.Name(playwright_method),
        )

        new_call = node.with_changes(func=new_func)

        self.conversion_stats["actions_converted"] += 1
        return new_call

    def _transform_webdriver_instantiation(self, node: cst.Call) -> cst.Call:
        """Transform webdriver.Chrome() → sync_playwright().start().chromium.launch().new_page()."""

        if not isinstance(node.func, cst.Attribute):
            return node

        browser_class = node.func.attr.value  # Chrome, Firefox, etc.
        selenium_class = f"webdriver.{browser_class}"

        playwright_instantiation = get_playwright_class_instantiation(selenium_class)

        if playwright_instantiation is None:
            return node

        # Determine the browser type
        browser_type = "chromium"  # default
        if browser_class == "Firefox":
            browser_type = "firefox"
        elif browser_class == "Safari":
            browser_type = "webkit"

        # Transform arguments to extract headless option
        headless = self._extract_headless_option(node.args)

        # Build: sync_playwright().start().chromium.launch(headless=X).new_page()
        # Step 1: sync_playwright()
        sync_playwright_call = cst.Call(func=cst.Name("sync_playwright"), args=[])

        # Step 2: .start()
        start_call = cst.Call(
            func=cst.Attribute(value=sync_playwright_call, attr=cst.Name("start")),
            args=[],
        )

        # Step 3: .chromium (or firefox/webkit)
        browser_attr = cst.Attribute(value=start_call, attr=cst.Name(browser_type))

        # Step 4: .launch(headless=X)
        launch_args = [
            cst.Arg(keyword=cst.Name("headless"), value=cst.Name(str(headless)))
        ]
        launch_call = cst.Call(
            func=cst.Attribute(value=browser_attr, attr=cst.Name("launch")),
            args=launch_args,
        )

        # Step 5: .new_page()
        new_page_call = cst.Call(
            func=cst.Attribute(value=launch_call, attr=cst.Name("new_page")), args=[]
        )

        self.conversion_stats["actions_converted"] += 1
        return new_page_call

    def _extract_headless_option(self, args: Sequence[cst.Arg]) -> bool:
        """Extract headless setting from Selenium options if present.

        Returns True (headless) if options are passed, assuming CI/automation context.
        Returns True by default for consistency - most converted tests run in CI.
        """
        # Look for options argument - if present, assume headless was intended
        for arg in args:
            if arg.keyword and arg.keyword.value == "options":
                # Options typically include --headless in CI environments
                # TODO: Parse the options object to detect actual headless setting
                return True

        # Default to headless=True for CI/automation consistency
        return True
