"""
Track which iframe a keyword call executes inside.

SeleniumLibrary switches frame context statefully — ``Select Frame`` redirects
every subsequent locator into that iframe until ``Unselect Frame`` returns to the
top document::

    Select Frame     id=popup
    Click Element    //button[@id='ok']      # resolved inside the iframe
    Unselect Frame

Playwright has no such ambient mode, and the Browser library's selector engines
do **not** pierce iframes on their own — a locator must say so explicitly with
the ``>>>`` chaining syntax::

    Click    id=popup >>> xpath=//button[@id='ok']

So dropping ``Select Frame`` (on the belief that frame context is handled
automatically) silently breaks every locator that followed it. This module
records, for each keyword call, the chain of frames enclosing it, so the
converter can build the piercing prefix.

Why a separate pass: the main transformer converts bottom-up
(``generic_visit`` before the body loop), which visits an ``IF``/``FOR`` block's
contents *before* the statements preceding it. Frame context is inherently
sequential, so it has to be resolved in document order first.
"""

from typing import Any

from robot.api.parsing import ModelVisitor
from robot.parsing.model.statements import KeywordCall

from .keyword_names import KeywordNames

#: Attribute stamped on each KeywordCall holding its enclosing frame chain,
#: outermost first. Private to this package; the RF model ignores unknown
#: attributes when serializing, which only walks tokens.
FRAME_CHAIN_ATTR = "_portwright_frame_chain"

_SELECT_FRAME = "Select Frame"
_UNSELECT_FRAME = "Unselect Frame"


def get_frame_chain(node: Any) -> tuple[str, ...]:
    """Return the (raw, unconverted) frame locators enclosing ``node``."""
    chain = getattr(node, FRAME_CHAIN_ATTR, ())
    return chain if isinstance(chain, tuple) else ()


class FrameScopeAnalyzer(ModelVisitor):
    """
    Annotate every ``KeywordCall`` with the iframe chain it executes inside.

    The stack resets at each test case / user keyword boundary, since frame
    context does not carry across them in any suite worth converting. Within a
    body it follows runtime semantics: a ``Select Frame`` inside an ``IF`` block
    stays in effect after the block ends, because that is what actually happens
    at runtime.
    """

    def __init__(self, names: KeywordNames | None = None) -> None:
        self._names = names or KeywordNames()
        self._stack: list[str] = []
        self.select_frame_count = 0

    def _reset(self) -> None:
        self._stack = []

    def visit_TestCase(self, node: Any) -> None:
        self._reset()
        self.generic_visit(node)
        self._reset()

    def visit_Keyword(self, node: Any) -> None:
        self._reset()
        self.generic_visit(node)
        self._reset()

    def visit_KeywordCall(self, node: KeywordCall) -> None:
        keyword = self._names.resolve(str(node.keyword or ""))

        if keyword == _SELECT_FRAME:
            args = [str(a) for a in node.args]
            if args:
                self._stack.append(args[0])
                self.select_frame_count += 1
            # Frame-switching keywords carry no chain themselves; the locator
            # they push is resolved relative to the frames already open.
            setattr(node, FRAME_CHAIN_ATTR, tuple(self._stack[:-1]))
            return

        if keyword == _UNSELECT_FRAME:
            setattr(node, FRAME_CHAIN_ATTR, tuple(self._stack))
            if self._stack:
                self._stack.pop()
            return

        setattr(node, FRAME_CHAIN_ATTR, tuple(self._stack))


def analyze_frame_scopes(model: Any, names: KeywordNames | None = None) -> int:
    """
    Stamp frame chains onto every keyword call in ``model``.

    Returns:
        How many ``Select Frame`` calls were found, so the caller can skip
        piercing work entirely for the common frameless suite.
    """
    analyzer = FrameScopeAnalyzer(names)
    analyzer.visit(model)
    return analyzer.select_frame_count
