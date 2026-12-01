"""
Attribute visitor for transforming attribute access patterns.

Handles leave_Attribute node transformations for properties like driver.current_url.
"""

import libcst as cst

from ...reporting.models import UnconvertedPattern
from ..element_tracking import ElementBindings
from ..locator_mappings import (
    ELEMENT_PROPERTIES_REQUIRING_CALLS,
    get_playwright_method_for_selenium_method,
)

_SELECT_PROPERTY_GUIDANCE: dict[str, str] = {
    "options": "Use locator.locator('option') to get all <option> elements.",
    "all_selected_options": (
        "No direct equivalent — use locator.locator('option:checked') "
        'or locator.evaluate("el => [...el.selectedOptions]").'
    ),
    "first_selected_option": (
        "No direct equivalent — use locator.locator('option:checked').first "
        'or locator.evaluate("el => el.selectedOptions[0]").'
    ),
}


def _is_driver_reference(expr: cst.BaseExpression) -> bool:
    """
    Check whether expr is `driver` or `self.driver` — the only receivers this
    tool treats as the Selenium WebDriver instance.

    Driver-level names (get, close, back, refresh, forward, title,
    page_source, ...) collide with common attribute/method names on unrelated
    objects (dict.get(), file.close(), config.get(), ...). Without this
    check, any `.get`/`.close`/etc. attribute access anywhere in the file
    gets silently rewritten regardless of what it's actually accessed on.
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


def _get_page_reference_for_attribute(node: cst.Attribute) -> cst.BaseExpression:
    """
    Determine the correct page reference based on the original driver reference.

    If the original access used self.driver.property, returns self.page
    If the original access used driver.property, returns page
    """
    # node.value is the object the property is accessed on (e.g., self.driver)
    driver_ref = node.value

    # Check if it's self.driver pattern
    if isinstance(driver_ref, cst.Attribute):
        if isinstance(driver_ref.value, cst.Name) and driver_ref.value.value == "self":
            if driver_ref.attr.value == "driver":
                # self.driver → self.page
                return cst.Attribute(value=cst.Name("self"), attr=cst.Name("page"))

    # Check if it's just "driver" name
    if isinstance(driver_ref, cst.Name) and driver_ref.value == "driver":
        return cst.Name("page")

    # Default to page
    return cst.Name("page")


#: Longest receiver text quoted in an element_property_receiver TODO
_MAX_RECEIVER_TEXT = 60


class AttributeVisitor:
    """
    Visitor methods for handling attribute access transformations.

    This class contains all logic for converting Selenium property access
    to their Playwright equivalents.
    """

    def __init__(
        self,
        conversion_stats: dict[str, int],
        pending_todos: list[str] | None = None,
        unconverted_patterns: list[UnconvertedPattern] | None = None,
    ) -> None:
        """
        Initialize the attribute visitor.

        Args:
            conversion_stats: Shared statistics dictionary to track conversions
        """
        self.conversion_stats = conversion_stats
        self.pending_todos: list[str] = (
            pending_todos if pending_todos is not None else []
        )
        self.unconverted_patterns: list[UnconvertedPattern] = (
            unconverted_patterns if unconverted_patterns is not None else []
        )
        #: Names known to hold elements in the file being converted; set per
        #: file by the transformer before the main pass
        self.element_bindings = ElementBindings()

    def leave_Attribute(
        self, original_node: cst.Attribute, updated_node: cst.Attribute
    ) -> cst.BaseExpression:
        """Transform attribute access patterns."""

        # Handle Select(...).options / .all_selected_options / .first_selected_option
        if self._is_select_property_access(updated_node):
            self._queue_select_property_todo(updated_node)
            return updated_node

        # Handle driver property access (current_url, title, page_source)
        if self._is_driver_property_access(updated_node):
            return self._transform_driver_property_access(updated_node)

        # Handle element property access (text, etc.)
        if self._is_element_property_access(updated_node):
            return self._transform_element_property_access(updated_node)

        return updated_node

    def _is_select_property_access(self, node: cst.Attribute) -> bool:
        """Check for Select(...).options / .all_selected_options / .first_selected_option."""
        if node.attr.value not in _SELECT_PROPERTY_GUIDANCE:
            return False
        obj = node.value
        if not isinstance(obj, cst.Call) or not isinstance(obj.func, cst.Name):
            return False
        return obj.func.value == "Select"

    def _queue_select_property_todo(self, node: cst.Attribute) -> None:
        """Queue a TODO comment for an unmappable Select(...) property access."""
        attr_name = node.attr.value
        guidance = _SELECT_PROPERTY_GUIDANCE[attr_name]
        todo_msg = f"# TODO: [portwright] Select(...).{attr_name} — {guidance}"
        self.pending_todos.append(todo_msg)
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="select_property",
                code_snippet=f"Select(...).{attr_name}",
                suggested_fix=guidance,
            )
        )

    def _is_driver_property_access(self, node: cst.Attribute) -> bool:
        """Check if this is a driver property access."""
        attr_name = node.attr.value

        # Don't transform find_element/find_elements here - CallVisitor handles these
        # because they need argument transformation too
        if attr_name in ("find_element", "find_elements"):
            return False

        if not _is_driver_reference(node.value):
            return False

        return (
            get_playwright_method_for_selenium_method(attr_name, "driver") is not None
        )

    def _is_element_property_access(self, node: cst.Attribute) -> bool:
        """Check if this is an element property access."""
        attr_name = node.attr.value
        return (
            get_playwright_method_for_selenium_method(attr_name, "element") is not None
        )

    def _transform_driver_property_access(self, node: cst.Attribute) -> cst.Attribute:
        """Transform driver property access like driver.current_url → page.url."""

        attr_name = node.attr.value
        playwright_property = get_playwright_method_for_selenium_method(
            attr_name, "driver"
        )

        if playwright_property is None:
            return node

        # Change driver.property to page.property (preserving self. if present)
        page_ref = _get_page_reference_for_attribute(node)
        new_attr = cst.Attribute(value=page_ref, attr=cst.Name(playwright_property))

        self.conversion_stats["actions_converted"] += 1
        return new_attr

    def _transform_element_property_access(
        self, node: cst.Attribute
    ) -> cst.BaseExpression:
        """Transform element property access like element.text → element.inner_text()."""

        attr_name = node.attr.value
        playwright_property = get_playwright_method_for_selenium_method(
            attr_name, "element"
        )

        if playwright_property is None:
            return node

        # Just change the attribute name, keep the same object
        new_attr = node.with_changes(attr=cst.Name(playwright_property))

        self.conversion_stats["actions_converted"] += 1
        if attr_name in ELEMENT_PROPERTIES_REQUIRING_CALLS:
            if not self.element_bindings.is_element(node.value):
                self._queue_receiver_todo(node, attr_name, playwright_property)
            # A Selenium property is never called, so this is not a Call's func
            return cst.Call(func=new_attr, args=[])
        return new_attr

    def _queue_receiver_todo(
        self, node: cst.Attribute, attr_name: str, playwright_property: str
    ) -> None:
        """Converted, but the receiver may not be an element: say so, never silently."""
        # One line, however the receiver is written: the TODO is a comment line
        # and the snippet a single stdout line
        receiver = " ".join(cst.Module(body=[]).code_for_node(node.value).split())
        if len(receiver) > _MAX_RECEIVER_TEXT:
            receiver = receiver[: _MAX_RECEIVER_TEXT - 1] + "…"
        snippet = f"{receiver}.{attr_name}"
        fix = (
            f"Converted to {receiver}.{playwright_property}() as a Selenium element "
            f"property, but portwright cannot tell where {receiver} comes from. If it "
            f"is not an element (e.g. a requests response), restore .{attr_name}"
        )
        self.pending_todos.append(f"# TODO: [portwright] {snippet} — {fix}")
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="element_property_receiver",
                code_snippet=snippet,
                suggested_fix=fix,
            )
        )
