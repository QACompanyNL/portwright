"""
Residue detector for the Robot Framework engine — a final catch-all pass.

Runs over the converted tree and flags every SeleniumLibrary call the main
transformer did not process. It goes by call, not by name: a name the
transformer knows proves nothing about a call it never reached, and several
keywords have the same name in both libraries.

What it is expected to find:

- ``[Template]`` / ``Test Template``: the arguments are in the data rows, so
  the keyword is never converted.
- fixtures (``[Setup]``, ``Suite Teardown`` …) the transformer leaves alone: no
  equivalent in Browser library, or two keywords (``Open Browser``).

Anything else is a position the transformer missed. Annotation only.
"""

from typing import Any, TypeVar

from robot.api.parsing import Comment, ModelTransformer, Token

from ..reporting.models import UnconvertedPattern
from .keyword_names import KeywordNames

_TODO_PREFIX = "# TODO: [portwright] Unconverted SeleniumLibrary reference — "

#: Stamped on every call the transformer has dealt with.
_PROCESSED_ATTR = "_portwright_processed"

NodeT = TypeVar("NodeT")


def mark_processed(node: NodeT) -> NodeT:
    """Record that the transformer converted this call, or decided to leave it."""
    setattr(node, _PROCESSED_ATTR, True)
    return node


def _get_indent(node: Any) -> str:
    if node.tokens and node.tokens[0].type == Token.SEPARATOR:
        return str(node.tokens[0].value)
    return ""


class RFResidueDetector(ModelTransformer):
    """Flags SeleniumLibrary calls the main transformer did not process."""

    def __init__(self, names: KeywordNames | None = None) -> None:
        super().__init__()
        self._names = names or KeywordNames()
        self.unconverted_patterns: list[UnconvertedPattern] = []

    @staticmethod
    def finding(node: Any, keyword: str) -> tuple[Comment, UnconvertedPattern]:
        """The TODO and the report entry for a call that was not converted."""
        args = [str(a) for a in getattr(node, "args", None) or ()]
        snippet = "    ".join([keyword, *args])
        comment = Comment.from_params(
            comment=f"{_TODO_PREFIX}{snippet}", indent=_get_indent(node)
        )
        pattern = UnconvertedPattern(
            pattern_type="rf_selenium_residue",
            code_snippet=snippet,
            suggested_fix=(
                "This still references a SeleniumLibrary keyword after "
                "conversion and needs to be converted to the Browser "
                "library manually."
            ),
        )
        return comment, pattern

    def _check(self, node: Any, name: Any) -> Any:
        keyword = str(name or "").strip()
        if getattr(node, _PROCESSED_ATTR, False) or not keyword:
            return node
        if self._names.resolve(keyword) is None:
            return node
        comment, pattern = self.finding(node, keyword)
        self.unconverted_patterns.append(pattern)
        return [comment, node]

    def visit_KeywordCall(self, node: Any) -> Any:  # noqa: N802
        return self._check(node, node.keyword)

    def visit_Setup(self, node: Any) -> Any:  # noqa: N802
        return self._check(node, node.name)

    def visit_Template(self, node: Any) -> Any:  # noqa: N802
        return self._check(node, node.value)

    visit_Teardown = visit_Setup
    visit_SuiteSetup = visit_Setup
    visit_SuiteTeardown = visit_Setup
    visit_TestSetup = visit_Setup
    visit_TestTeardown = visit_Setup
    visit_TestTemplate = visit_Template
