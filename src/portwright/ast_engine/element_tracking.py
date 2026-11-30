"""Which names hold Selenium elements, so element properties are only converted silently on them.

Selenium's ``element.text`` (and ``size``, ``location``) are matched by name,
and the same names exist on other objects: a ``requests`` response has ``.text``.
This pre-pass, over the original Selenium code, records the names that are
known to hold an element or a list of elements:

- assigned from ``find_element`` / ``find_elements`` (any receiver, so
  ``element.find_element(...)`` too), or from
  ``WebDriverWait(...).until(EC.<element condition>(...))``
- assigned from an index into a known list of elements
- the target of a ``for`` loop or comprehension over a known list

Names are plain names or dotted attributes (``self.welcome``). Like the JS
engine's driver tracking, this is file-wide, not scoped per function. A name
also assigned anything else in the file is not known: it may not be an element
everywhere. A property on anything not known is still converted, but flagged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import libcst as cst

#: Expected conditions that return one element / a list of elements
SINGLE_ELEMENT_CONDITIONS = frozenset(
    {
        "presence_of_element_located",
        "visibility_of_element_located",
        "element_to_be_clickable",
    }
)
ELEMENT_LIST_CONDITIONS = frozenset(
    {"presence_of_all_elements_located", "visibility_of_all_elements_located"}
)


def dotted_name(node: cst.BaseExpression) -> str | None:
    """``x`` or ``self.x`` (any chain of names) as a string, else None."""
    if isinstance(node, cst.Name):
        return node.value
    if isinstance(node, cst.Attribute):
        base = dotted_name(node.value)
        return f"{base}.{node.attr.value}" if base else None
    return None


def _method_name(node: cst.BaseExpression) -> str | None:
    if isinstance(node, cst.Call) and isinstance(node.func, cst.Attribute):
        return node.func.attr.value
    return None


def _until_condition(node: cst.BaseExpression) -> str | None:
    """The EC condition name of ``<wait>.until(EC.<condition>(...))``."""
    if _method_name(node) != "until" or not isinstance(node, cst.Call):
        return None
    if not node.args:
        return None
    condition = node.args[0].value
    if isinstance(condition, cst.Call):
        func = condition.func
        if isinstance(func, cst.Attribute):
            return func.attr.value
        if isinstance(func, cst.Name):
            return func.value
    return None


@dataclass
class ElementBindings:
    """Names known to hold an element or a list of elements in one file."""

    elements: set[str] = field(default_factory=set)
    lists: set[str] = field(default_factory=set)
    #: Names also assigned something that is not an element (or list)
    others: set[str] = field(default_factory=set)

    def is_element(self, node: cst.BaseExpression) -> bool:
        """An element, in the original code or as the main pass rewrote it."""
        name = dotted_name(node)
        if name is not None:
            return name in self.elements and name not in self.others
        method = _method_name(node)
        if method in ("find_element", "locator"):
            return True
        if _until_condition(node) in SINGLE_ELEMENT_CONDITIONS:
            return True
        if isinstance(node, cst.Subscript):
            return self.is_list(node.value)
        return False

    def is_list(self, node: cst.BaseExpression) -> bool:
        name = dotted_name(node)
        if name is not None:
            return name in self.lists and name not in self.others
        method = _method_name(node)
        if method == "find_elements":
            return True
        if method == "all" and isinstance(node, cst.Call):
            # page.locator(...).all(), what find_elements becomes
            return isinstance(node.func, cst.Attribute) and (
                _method_name(node.func.value) == "locator"
            )
        return _until_condition(node) in ELEMENT_LIST_CONDITIONS


class _Collector(cst.CSTVisitor):
    """One pass: classify each binding with what the previous pass knew."""

    def __init__(self, known: ElementBindings) -> None:
        self.known = known
        self.found = ElementBindings()

    def _bind(self, target: cst.BaseExpression, value: cst.BaseExpression) -> None:
        name = dotted_name(target)
        if name is None:
            return
        if self.known.is_element(value):
            self.found.elements.add(name)
        elif self.known.is_list(value):
            self.found.lists.add(name)
        else:
            self.found.others.add(name)

    def visit_Assign(self, node: cst.Assign) -> None:
        for target in node.targets:
            self._bind(target.target, node.value)

    def visit_AnnAssign(self, node: cst.AnnAssign) -> None:
        if node.value is not None:
            self._bind(node.target, node.value)

    def _bind_loop(
        self, target: cst.BaseExpression, iterable: cst.BaseExpression
    ) -> None:
        name = dotted_name(target)
        if name is None:
            return
        if self.known.is_list(iterable):
            self.found.elements.add(name)
        else:
            self.found.others.add(name)

    def visit_For(self, node: cst.For) -> None:
        self._bind_loop(node.target, node.iter)

    def visit_CompFor(self, node: cst.CompFor) -> None:
        self._bind_loop(node.target, node.iter)


#: Each pass can only learn from names bound in the previous one; real files
#: settle in two or three passes, and this bounds a pathological reassignment cycle.
_MAX_PASSES = 10


def collect_element_bindings(module: cst.Module) -> ElementBindings:
    """Repeat until nothing changes, so the order of definitions does not matter."""
    known = ElementBindings()
    for _ in range(_MAX_PASSES):
        collector = _Collector(known)
        module.visit(collector)
        if collector.found == known:
            break
        known = collector.found
    return known
