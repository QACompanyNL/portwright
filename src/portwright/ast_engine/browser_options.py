"""Selenium browser options: removed with the browser setup, never dropped silently.

Playwright takes browser settings as ``launch()`` / ``new_context()`` arguments,
not as an options object, so the converter removes the options object and every
statement that configures it (``o.add_argument(...)``, ``o.headless = True``),
whatever the variable is called. A setting such as a window size or a proxy
would then be lost without a word: the browser setup gets one TODO that lists
what was dropped, and an options argument the converter cannot see into
(``options=build_options()``) is flagged the same way.
"""

from __future__ import annotations

import libcst as cst

from .element_tracking import dotted_name

#: Selenium's options classes, imported (``Options()``) or via ``webdriver.``
OPTIONS_CLASSES = frozenset(
    {
        "Options",
        "ChromeOptions",
        "FirefoxOptions",
        "EdgeOptions",
        "SafariOptions",
        "IeOptions",
    }
)

#: Browser classes whose constructor the converter replaces with Playwright's setup
BROWSER_CLASSES = frozenset(
    {"Chrome", "Firefox", "Edge", "Safari", "Ie", "ChromiumEdge"}
)

#: Keyword arguments of a browser constructor that carry options
OPTIONS_KEYWORDS = frozenset({"options", "chrome_options", "firefox_options"})

#: Longest list of dropped settings quoted in the TODO and the stdout snippet
_MAX_SNIPPET = 160

GUIDANCE = (
    "Playwright takes these as launch() or new_context() arguments (headless, "
    "args=[...], proxy, viewport, accept_downloads): add the ones the tests need"
)


def _class_name(func: cst.BaseExpression) -> str | None:
    if isinstance(func, cst.Name):
        return func.value
    if isinstance(func, cst.Attribute) and dotted_name(func.value) == "webdriver":
        return func.attr.value
    return None


def is_options_constructor(node: cst.BaseExpression) -> bool:
    return isinstance(node, cst.Call) and _class_name(node.func) in OPTIONS_CLASSES


def is_browser_constructor(node: cst.BaseExpression) -> bool:
    return isinstance(node, cst.Call) and _class_name(node.func) in BROWSER_CLASSES


def options_argument(call: cst.Call) -> cst.Arg | None:
    for arg in call.args:
        if arg.keyword is not None and arg.keyword.value in OPTIONS_KEYWORDS:
            return arg
    return None


def code_of(node: cst.CSTNode) -> str:
    """Source of a node on one line (a TODO is one comment line)."""
    return " ".join(cst.Module(body=[]).code_for_node(node).split())


def dropped_snippet(settings: list[str], argument: str | None) -> str:
    """What the TODO and the stdout snippet quote, on one line."""
    text = "; ".join(settings) if settings else f"options={argument}"
    if len(text) > _MAX_SNIPPET:
        text = text[: _MAX_SNIPPET - 1] + "…"
    return text


class _Collector(cst.CSTVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()

    def _bind(self, target: cst.BaseExpression, value: cst.BaseExpression) -> None:
        name = dotted_name(target)
        if name is not None and is_options_constructor(value):
            self.names.add(name)

    def visit_Assign(self, node: cst.Assign) -> None:
        for target in node.targets:
            self._bind(target.target, node.value)

    def visit_AnnAssign(self, node: cst.AnnAssign) -> None:
        if node.value is not None:
            self._bind(node.target, node.value)


def collect_options_names(module: cst.Module) -> set[str]:
    """Names (``o``, ``self.opts``) assigned a Selenium options object in the file."""
    collector = _Collector()
    module.visit(collector)
    return collector.names
