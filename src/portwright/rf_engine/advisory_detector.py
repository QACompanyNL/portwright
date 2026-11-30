"""
Advisory pass: flag converted code that is syntactically valid but likely to
behave differently under Playwright than it did under Selenium.

Everything here is **annotation only** — it never rewrites a keyword. Each
finding is a judgement call that depends on the page under test, and silently
guessing wrong would change what a test asserts. The trade this tool makes
consistently is a TODO a reviewer can dismiss in seconds over a silent
behaviour change they'd have to debug from a failing run.

The seven checks correspond to failure modes seen repeatedly in a real
migration:

``rf_strict_mode_risk``
    Selenium quietly returned the *first* match for an ambiguous locator;
    Playwright raises on multiple matches. Only clearly-generic locators are
    flagged (see :func:`_is_strict_mode_risky`) — flagging every non-unique
    locator would bury the signal.

``rf_element_state_depth``
    ``attached``/``detached`` only assert DOM presence. An element can be
    attached and still invisible or non-interactable, which is usually what the
    original check actually meant.

``rf_unnecessary_sleep``
    Playwright auto-waits, so a fixed ``Sleep`` is usually dead time — and
    sometimes masks a real race.

A visibility wait immediately followed by an action on the same locator is
counted (``waits_before_action``), not flagged: the action waits for that state
too, the wait is harmless, and removing it would show as a lost check in parity.

``rf_ajax_race``
    A read immediately after an action that triggers an AJAX reload. Selenium's
    implicit wait absorbed the delay; Playwright issues the read straight away.

``rf_option_click``
    Playwright cannot click an ``<option>`` element — a native select must be
    driven with ``Select Options By``.

``rf_locator_name_mismatch``
    The emitted strategy prefix contradicts the variable's *name*
    (``xpath=${CSS_BUTTON}``). This output is **correct** — the prefix comes
    from the variable's value, which is the whole point of the resolver — but
    it reads as an obvious error, and "correcting" it to match the name
    silently produces a locator that never matches. Unlike the other six, this
    advisory exists to stop an edit rather than to prompt one.
"""

import re
from typing import Any

from robot.api.parsing import Comment, ModelTransformer, Token
from robot.parsing.model.statements import KeywordCall

from ..reporting.models import UnconvertedPattern
from .nested_calls import convert_nested_calls, runs_keywords

#: The advisory family of the stdout contract (``spec/stdout-contract.md``):
#: converted, valid, worth a look.
ADVISORY_PATTERN_TYPES = frozenset(
    {
        "rf_strict_mode_risk",
        "rf_element_state_depth",
        "rf_unnecessary_sleep",
        "rf_redundant_wait",
        "rf_ajax_race",
        "rf_option_click",
        "rf_locator_name_mismatch",
        "rf_iframe_scope",
        "rf_manual_review",
        "rf_frame_text",
    }
)

_TODO_PREFIX = "# TODO: [portwright] "

#: Browser library keywords that act on an element and already auto-wait for it
#: to be actionable.
_ACTION_KEYWORDS = frozenset(
    {
        "click",
        "click with options",
        "fill text",
        "type text",
        "check checkbox",
        "uncheck checkbox",
        "select options by",
        "hover",
        "focus",
    }
)

#: Keywords that read state back out of the page.
_READ_KEYWORDS = frozenset(
    {
        "get text",
        "get attribute",
        "get property",
        "get element states",
        "get selected options",
        "get table cell element",
        "get element count",
    }
)

#: Actions that commonly trigger an AJAX reload of the region being read next.
_AJAX_TRIGGER_KEYWORDS = frozenset(
    {
        "select options by",
        "check checkbox",
        "uncheck checkbox",
        "click",
    }
)

#: Locator shapes specific enough that a multiple-match failure is unlikely.
_UNIQUE_MARKERS = (
    "@id=",
    "@name=",
    "@data-",
    "#",
    "[1]",
    "[2]",
    "[last()]",
    "id=",
    "text=",
    "data-testid",
)

_INDEX_PATTERN = re.compile(r"\[\s*(?:\d+|last\(\s*\))\s*\]")

#: A bare tag step with no predicate at all: //tr, //td, //input, //div/span
_BARE_XPATH_STEP = re.compile(r"^(?:xpath=)?(?://|/)[A-Za-z][\w.-]*(?:/[\w.*-]+)*$")

#: A class-only predicate: //div[@class='x'] — very often matches many nodes.
_CLASS_ONLY_XPATH = re.compile(
    r"^(?:xpath=)?(?://|/)[A-Za-z][\w.-]*\[\s*@class\s*=\s*[\"'][^\"']*[\"']\s*\]$"
)

#: A bare CSS tag or single class: .btn, div, span.item
_BARE_CSS = re.compile(r"^(?:css=)?[A-Za-z]?[\w-]*(?:\.[\w-]+)?$")

#: Strategy words unambiguous enough that their presence in a variable name is
#: a claim about the variable's contents. ``id``, ``name``, ``class`` and
#: ``link`` are deliberately excluded: they are ordinary words in RF variable
#: names (``${VALID_USER}``, ``${NAME_FIELD}``, ``${LINK_URL}``) and matching
#: them would produce far more false positives than findings.
_NAME_STRATEGY_WORDS = frozenset({"xpath", "css"})

#: A converted locator that is exactly ``<strategy>=${VAR}``.
_PREFIXED_VARIABLE = re.compile(r"^([A-Za-z_]+)=\$\{([^{}]+)\}$")

#: Split a variable name on separators *and* on lower→upper transitions, so
#: both ``CSS_BUTTON`` and ``cssButton`` yield a "css" segment.
_NAME_SEGMENTS = re.compile(r"[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])")


def _name_claims_strategy(variable_name: str) -> str | None:
    """Return the locator strategy a variable's *name* advertises, if any."""
    for segment in _NAME_SEGMENTS.split(variable_name):
        lowered = segment.lower()
        if lowered in _NAME_STRATEGY_WORDS:
            return lowered
    return None


def _locator_name_mismatch(locator: str) -> tuple[str, str] | None:
    """Does this locator's prefix contradict the strategy word in its name?

    Returns ``(emitted_prefix, claimed_strategy)`` on a mismatch, else ``None``.
    """
    # Consistent with the strict-mode check: in a ">>>" frame chain only the
    # final segment names the target element.
    candidate = locator.split(">>>")[-1].strip()
    match = _PREFIXED_VARIABLE.match(candidate)
    if not match:
        return None
    prefix = match.group(1).lower()
    claimed = _name_claims_strategy(match.group(2))
    if claimed is None or claimed == prefix:
        return None
    return prefix, claimed


def _get_indent(node: Any) -> str:
    if node.tokens and node.tokens[0].type == Token.SEPARATOR:
        return node.tokens[0].value
    return ""


def _keyword_of(node: KeywordCall) -> str:
    return str(node.keyword or "").strip().lower()


def _args_of(node: KeywordCall) -> list[str]:
    return [str(a) for a in node.args]


def _sleeps(name: str, args: list[str]) -> bool:
    """A fixed ``Sleep``, also as ``BuiltIn.Sleep`` or held by ``Run Keyword …``.
    ``Wait Until Keyword Succeeds`` retries a keyword: not a fixed sleep."""
    bare = name.strip()
    if bare.lower().startswith("builtin."):
        bare = bare[len("builtin.") :]
    if bare.lower().replace(" ", "").replace("_", "") == "sleep":
        return True
    if not runs_keywords(name):
        return False
    found = False

    def inner(keyword: str, call_args: list[str]) -> list[str]:
        nonlocal found
        found = found or _sleeps(keyword, call_args)
        return [keyword, *call_args]

    convert_nested_calls(name, args, inner)
    return found


_SLEEP_ADVISORY = (
    "rf_unnecessary_sleep",
    "Fixed 'Sleep' — Playwright auto-waits before every action, "
    "so this is usually dead time and can hide a real race.",
    "Remove it, or replace with an explicit "
    "'Wait For Elements State' on what you're actually waiting for.",
)


def _is_strict_mode_risky(locator: str) -> bool:
    """Is this locator generic enough that it plausibly matches many elements?

    Deliberately conservative — a locator naming an id, a name, a data
    attribute or an explicit index is treated as specific enough, and only
    clearly generic shapes are flagged.
    """
    # A ">>>" chain is frame-piercing: only the segment after the last arrow
    # identifies the target element, so judge that alone. A unique-looking
    # frame selector says nothing about how many elements match inside it.
    candidate = locator.split(">>>")[-1].strip()
    if not candidate or "${" in candidate:
        # A variable's value isn't known here; the variable resolver handles
        # strategy inference, but cardinality genuinely can't be judged.
        return False
    if _INDEX_PATTERN.search(candidate):
        return False
    lowered = candidate.lower()
    if any(marker in lowered for marker in _UNIQUE_MARKERS):
        return False
    return bool(
        _BARE_XPATH_STEP.match(candidate)
        or _CLASS_ONLY_XPATH.match(candidate)
        or _BARE_CSS.match(candidate)
    )


def _targets_option_element(locator: str) -> bool:
    """Does this locator point at an ``<option>``? Playwright can't click one."""
    lowered = locator.lower()
    return bool(
        re.search(r"(?:^|[/\s>])option\b", lowered)
        or "option[" in lowered
        or "'option'" in lowered
    )


class RFAdvisoryDetector(ModelTransformer):
    """Annotate converted code with Selenium/Playwright behavioural differences."""

    def __init__(self) -> None:
        super().__init__()
        self.unconverted_patterns: list[UnconvertedPattern] = []
        self._advisories: dict[int, list[tuple[str, str, str]]] = {}
        #: visibility waits right before an action on the same locator
        self.waits_before_action = 0

    # ---- body-level (adjacency) analysis -------------------------------

    def _add(self, node: KeywordCall, kind: str, message: str, fix: str) -> None:
        self._advisories.setdefault(id(node), []).append((kind, message, fix))

    def _scan_body(self, body: list[Any]) -> None:
        """Look at consecutive keyword calls for adjacency-dependent findings."""
        calls = [item for item in body if isinstance(item, KeywordCall)]
        for index, node in enumerate(calls):
            keyword = _keyword_of(node)
            args = _args_of(node)
            nxt = calls[index + 1] if index + 1 < len(calls) else None

            if nxt is None:
                continue
            next_keyword = _keyword_of(nxt)
            next_args = _args_of(nxt)

            # A visibility wait immediately before an action on the same
            # locator — the action already waits for actionability.
            if (
                keyword == "wait for elements state"
                and len(args) >= 2
                and args[1].strip().lower() == "visible"
                and next_keyword in _ACTION_KEYWORDS
                and next_args
                and next_args[0] == args[0]
            ):
                self.waits_before_action += 1

            # A read straight after an AJAX-triggering action.
            if keyword in _AJAX_TRIGGER_KEYWORDS and next_keyword in _READ_KEYWORDS:
                self._add(
                    nxt,
                    "rf_ajax_race",
                    f"'{next_keyword}' reads the page immediately after "
                    f"'{keyword}'. Selenium's implicit wait absorbed any AJAX "
                    "reload here; Playwright reads straight away.",
                    "If this action triggers an AJAX update, add an explicit "
                    "'Wait For Elements State ... visible' before the read.",
                )

    def _visit_container(self, node: Any) -> Any:
        if hasattr(node, "body"):
            self._scan_body(list(node.body))
        return self.generic_visit(node)

    def visit_TestCase(self, node: Any) -> Any:
        return self._visit_container(node)

    def visit_Keyword(self, node: Any) -> Any:
        return self._visit_container(node)

    def visit_For(self, node: Any) -> Any:
        return self._visit_container(node)

    def visit_If(self, node: Any) -> Any:
        return self._visit_container(node)

    def visit_While(self, node: Any) -> Any:
        return self._visit_container(node)

    def visit_Try(self, node: Any) -> Any:
        return self._visit_container(node)

    def visit_Group(self, node: Any) -> Any:
        return self._visit_container(node)

    # ---- per-call analysis --------------------------------------------

    def _single_call_advisories(self, node: KeywordCall) -> list[tuple[str, str, str]]:
        keyword = _keyword_of(node)
        args = _args_of(node)
        found: list[tuple[str, str, str]] = []

        if _sleeps(str(node.keyword or ""), args):
            found.append(_SLEEP_ADVISORY)

        if (
            keyword == "wait for elements state"
            and len(args) >= 2
            and args[1].strip().lower() in ("attached", "detached")
            # the page's text (Wait Until Page Contains): presence is the check
            and not args[0].startswith("xpath=/html[contains(")
        ):
            found.append(
                (
                    "rf_element_state_depth",
                    f"Waits only for '{args[1].strip()}' (DOM presence). An "
                    "element can be attached yet invisible or not interactable.",
                    "Use 'visible' instead unless this check is deliberately "
                    "presence-only.",
                )
            )

        if args and keyword in ("click", "click with options"):
            if _targets_option_element(args[0]):
                found.append(
                    (
                        "rf_option_click",
                        "Clicking an '<option>' element does not work in "
                        "Playwright — a native select has no clickable options.",
                        "Use 'Select Options By    <select-locator>    "
                        "label|value|index    <value>' on the parent <select>.",
                    )
                )

        # counting is never strict
        if args and keyword in (_ACTION_KEYWORDS | _READ_KEYWORDS) - {
            "get element count"
        }:
            if _is_strict_mode_risky(args[0].removesuffix(" >> visible=true")):
                found.append(
                    (
                        "rf_strict_mode_risk",
                        f"Locator '{args[0]}' looks generic. Selenium silently "
                        "used the first match; Playwright raises a strict-mode "
                        "error if it matches more than one element.",
                        "Make it unique, or add an explicit index such as "
                        "'(...)[1]' if taking the first match is intended.",
                    )
                )

        # Not gated on a keyword list: the "<strategy>=${VAR}" shape is specific
        # enough to be a locator wherever it appears.
        for arg in args:
            mismatch = _locator_name_mismatch(arg)
            if mismatch is None:
                continue
            prefix, claimed = mismatch
            found.append(
                (
                    "rf_locator_name_mismatch",
                    f"Locator '{arg}' carries a '{prefix}=' prefix but its name "
                    f"says '{claimed}'. The prefix is derived from the "
                    "variable's value and is correct — the name is stale.",
                    f"Leave the prefix as-is: changing it to '{claimed}=' to "
                    "match the name produces a locator that silently never "
                    "matches. Optionally rename the variable instead, after "
                    "checking every reference including imported .resource files.",
                )
            )

        return found

    def visit_Setup(self, node: Any) -> Any:  # noqa: N802
        """A fixed sleep in a setup or teardown, of a test, keyword or suite."""
        name = str(node.name or "")
        args = [str(a) for a in node.args]
        if not name or not _sleeps(name, args):
            return node
        kind, message, fix = _SLEEP_ADVISORY
        self.unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type=kind,
                code_snippet="    ".join([name, *args]),
                suggested_fix=fix,
            )
        )
        indent = _get_indent(node) if node.tokens[0].type == Token.SEPARATOR else ""
        return [
            Comment.from_params(comment=f"{_TODO_PREFIX}{message}", indent=indent),
            node,
        ]

    visit_Teardown = visit_Setup
    visit_SuiteSetup = visit_Setup
    visit_SuiteTeardown = visit_Setup
    visit_TestSetup = visit_Setup
    visit_TestTeardown = visit_Setup

    def visit_KeywordCall(self, node: KeywordCall) -> Any:
        advisories = [
            *self._advisories.get(id(node), []),
            *self._single_call_advisories(node),
        ]
        if not advisories:
            return node

        args = _args_of(node)
        raw_name = str(node.keyword or "").strip()
        snippet = "    ".join([raw_name, *args]) if args else raw_name
        indent = _get_indent(node)

        comments = []
        for kind, message, fix in advisories:
            comments.append(
                Comment.from_params(comment=f"{_TODO_PREFIX}{message}", indent=indent)
            )
            self.unconverted_patterns.append(
                UnconvertedPattern(
                    pattern_type=kind,
                    code_snippet=snippet,
                    suggested_fix=fix,
                )
            )

        return [*comments, node]
