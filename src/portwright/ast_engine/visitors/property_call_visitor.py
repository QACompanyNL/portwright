"""
Post-processing visitor to wrap Playwright properties in method calls.

Some Playwright properties require method calls (title(), content()) while
Selenium accesses them as properties. This visitor runs after the main
transformation to wrap these in Call nodes.
"""

import libcst as cst
from libcst.metadata import ParentNodeProvider

from ..locator_mappings import requires_method_call


class PropertyToMethodCallVisitor(cst.CSTTransformer):
    """
    Transforms Playwright property access to method calls where needed.

    This handles cases where Selenium properties become Playwright methods:
    - page.title → page.title()
    - page.content → page.content()

    But leaves actual properties alone:
    - page.url → page.url (stays as property)

    Also prevents double-wrapping if the attribute is already in a Call node.
    """

    METADATA_DEPENDENCIES = (ParentNodeProvider,)

    def __init__(self) -> None:
        super().__init__()
        self.transformations_made = 0

    def leave_Attribute(
        self, original_node: cst.Attribute, updated_node: cst.Attribute
    ) -> cst.BaseExpression:
        """
        Check if this attribute needs to be wrapped in a method call.

        We only transform if:
        1. The attribute is on a 'page' object (self.page or page)
        2. The property requires a method call in Playwright
        3. The attribute is NOT already the func of a Call node
        """
        # Check if this is a page.property pattern
        if not self._is_page_property(updated_node):
            return updated_node

        property_name = updated_node.attr.value

        # Check if this property requires a method call
        if not requires_method_call(property_name):
            return updated_node

        # Check if this attribute is already being called (i.e., it's already page.title())
        # We check the parent to see if it's a Call node with this attribute as the func
        try:
            parent = self.get_metadata(ParentNodeProvider, original_node)
            if isinstance(parent, cst.Call) and parent.func == original_node:
                # Already a call - don't wrap again
                return updated_node
        except KeyError:
            # Metadata not available, proceed with caution
            pass

        # Wrap in a Call node
        call_node = cst.Call(func=updated_node, args=[])
        self.transformations_made += 1
        return call_node

    def _is_page_property(self, node: cst.Attribute) -> bool:
        """Check if this attribute is accessing a property on a page object."""
        # Check for page.property pattern
        if isinstance(node.value, cst.Name) and node.value.value == "page":
            return True

        # Check for self.page.property pattern
        if isinstance(node.value, cst.Attribute):
            if (
                isinstance(node.value.value, cst.Name)
                and node.value.value.value == "self"
                and node.value.attr.value == "page"
            ):
                return True

        return False
