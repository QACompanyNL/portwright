"""
Resolve Robot Framework variable values so locator prefixes can be inferred
from what a variable actually *contains*, not from how its reference is spelled.

SeleniumLibrary lets an unprefixed locator default to a configured strategy,
so suites routinely store a full XPath in a variable and pass it bare::

    *** Variables ***
    ${ROW_LOCATOR}    //table[@id='results']//tr

    *** Keywords ***
    Read Row
        Get Text    ${ROW_LOCATOR}

The literal argument text is ``${ROW_LOCATOR}`` — it does not start with ``//``,
so a purely syntactic check cannot tell it apart from an id and falls back to
``--default-prefix`` (``id=``), silently producing a locator that never matches.
This module closes that gap by collecting ``*** Variables ***`` entries (plus
simple ``Set Variable`` assignments) from the file and its imported resources,
then inferring the strategy from the stored value.

Deliberately conservative: inference only fires when the locator *is* a
variable reference (optionally wrapped for indexing, as in
``(${ROW_LOCATOR})[last()]``). A composed selector such as ``div.${CLASS}``
is left alone, because there the variable holds a fragment rather than a
whole selector and its value says nothing about the strategy of the whole.
"""

import re
from pathlib import Path
from typing import Any, NamedTuple

from robot.api import get_model
from robot.api.parsing import ModelVisitor
from robot.parsing.model.statements import KeywordCall, Variable

from .dependency_analyzer import DependencyAnalyzer

#: A single ``${...}``/``@{...}``/``&{...}`` reference. Inner braces are excluded
#: so nested/dict access (``${d}[k]``) doesn't swallow trailing text.
_VARIABLE_REF = re.compile(r"[$@&]\{([^{}]+)\}")

#: Returned by :func:`infer_prefix_from_value` when the stored value already
#: carries its own strategy (``xpath=//div``) and so must be emitted bare —
#: distinct from ``None``, which means "undecidable, caller should fall back".
PREFIX_ALREADY_PRESENT = ""

#: Strategy names that may legitimately lead a locator value. Used only to spot
#: a value that already carries a prefix; not for conversion.
_KNOWN_STRATEGIES = frozenset(
    {
        "id",
        "name",
        "css",
        "xpath",
        "link",
        "link text",
        "partial link",
        "partial link text",
        "class",
        "class name",
        "tag",
        "tag name",
        "text",
        "data",
        "dom",
        "sizzle",
        "jquery",
    }
)

#: How many variable-to-variable hops to follow before giving up.
_MAX_RESOLUTION_DEPTH = 5


def normalize_variable_name(name: str) -> str:
    """
    Reduce a variable name to a canonical lookup key.

    Robot Framework matches variable names case-insensitively and ignores
    spaces and underscores, so ``${MY_VAR}``, ``${myvar}`` and ``${My Var}``
    are the same variable.

    Examples:
        >>> normalize_variable_name("${MY_VAR}")
        'myvar'
        >>> normalize_variable_name("My Var")
        'myvar'
    """
    inner = name.strip()
    match = _VARIABLE_REF.fullmatch(inner)
    if match:
        inner = match.group(1)
    # Drop any item-access suffix, e.g. "DICT}[key]" leftovers.
    inner = inner.split("}")[0]
    return inner.strip().lower().replace("_", "").replace(" ", "")


class _VariableCollector(ModelVisitor):
    """Collect statically-known variable values from one parsed model."""

    def __init__(self) -> None:
        self.variables: dict[str, str] = {}

    def visit_Variable(self, node: Variable) -> None:
        """A ``*** Variables ***`` table entry."""
        name = normalize_variable_name(str(node.name or ""))
        values = [str(v) for v in node.value]
        # Only scalars are useful as locators; a list variable has no single value.
        if name and len(values) == 1:
            self.variables.setdefault(name, values[0])

    def visit_KeywordCall(self, node: KeywordCall) -> None:
        """A ``${x} =    Set Variable    //div`` assignment."""
        keyword = str(node.keyword or "").strip().lower()
        if keyword != "set variable":
            return
        assign = [str(a) for a in node.assign]
        args = [str(a) for a in node.args]
        if len(assign) != 1 or len(args) != 1:
            return
        # Assignment tokens may carry a trailing "=" ("${x} =").
        name = normalize_variable_name(assign[0].rstrip("= "))
        if name:
            self.variables.setdefault(name, args[0])


def collect_variables_from_model(model: Any) -> dict[str, str]:
    """Collect variable name → value pairs from an already-parsed model."""
    collector = _VariableCollector()
    collector.visit(model)
    return collector.variables


def collect_imported_variables(file_path: Path) -> dict[str, str]:
    """
    Collect variables from every ``.robot``/``.resource`` that ``file_path``
    imports, transitively.

    Variables defined in ``.py`` Variables files are *not* readable statically
    and are intentionally absent — callers must treat a missing name as
    "unresolvable" rather than assuming a default.
    """
    variables: dict[str, str] = {}
    try:
        graph = DependencyAnalyzer.analyze(file_path)
    except Exception:
        # Dependency resolution is best-effort — a broken import must not take
        # down the conversion, it just narrows what we can resolve.
        return variables

    for resource in graph.resources:
        if resource.suffix.lower() not in (".robot", ".resource"):
            continue
        try:
            imported = collect_variables_from_model(get_model(str(resource)))
        except Exception:
            continue
        # Imported values are only a fallback for names the root file defines.
        for name, value in imported.items():
            variables.setdefault(name, value)

    return variables


def collect_variables_for_source(
    model: Any, source_path: Path | None = None
) -> dict[str, str]:
    """
    Collect variables visible to an already-parsed model.

    Args:
        model: The parsed model actually being converted. Its own definitions
            take precedence — important when the in-memory source differs from
            what is on disk.
        source_path: Where that source came from, if known. Supplies the import
            graph; without it only the model's own variables are resolvable.

    Returns:
        Mapping of normalized variable name to its literal value.
    """
    variables: dict[str, str] = {}
    if source_path is not None:
        variables.update(collect_imported_variables(source_path))
    variables.update(collect_variables_from_model(model))
    return variables


def collect_variables(file_path: Path, include_imports: bool = True) -> dict[str, str]:
    """
    Collect variables visible to ``file_path``, reading it from disk.

    Args:
        file_path: The Robot Framework file being converted.
        include_imports: Whether to also read imported resource files.

    Returns:
        Mapping of normalized variable name to its literal value.
    """
    try:
        model = get_model(str(file_path))
    except Exception:
        return collect_imported_variables(file_path) if include_imports else {}

    return collect_variables_for_source(
        model, source_path=file_path if include_imports else None
    )


def _has_explicit_strategy(value: str) -> bool:
    """Does this value already lead with a ``strategy=``/``strategy:`` prefix?"""
    for separator in ("=", ":"):
        index = value.find(separator)
        if index > 0 and value[:index].strip().lower() in _KNOWN_STRATEGIES:
            return True
    return False


def infer_prefix_from_value(value: str) -> str | None:
    """
    Infer the locator strategy a value implies.

    Returns:
        ``"xpath"``/``"css"`` when the value's shape is unambiguous,
        :data:`PREFIX_ALREADY_PRESENT` (empty string) when it already carries
        its own strategy prefix, or ``None`` when undecidable.

    Examples:
        >>> infer_prefix_from_value("//table[@id='x']//tr")
        'xpath'
        >>> infer_prefix_from_value("(//div)[1]")
        'xpath'
        >>> infer_prefix_from_value(".//span")
        'xpath'
        >>> infer_prefix_from_value("#main")
        'css'
        >>> infer_prefix_from_value("xpath=//div") == PREFIX_ALREADY_PRESENT
        True
        >>> infer_prefix_from_value("submit_button") is None
        True
    """
    stripped = value.strip()
    if not stripped:
        return None

    if _has_explicit_strategy(stripped):
        return PREFIX_ALREADY_PRESENT

    # Peel leading parens used to wrap an indexed XPath: (//div)[1]
    core = stripped.lstrip("(")

    # Order matters: "..", "./" and ".//" are XPath, a bare "." leads a CSS class.
    if core.startswith(("//", "/", "..", "./")):
        return "xpath"
    if core.startswith(("#", "[", ".")):
        return "css"
    return None


def _leading_variable(locator: str) -> str | None:
    """
    Return the variable name when ``locator`` is a whole-selector variable
    reference, else ``None``.

    Accepts a bare ``${VAR}`` and the indexed-XPath wrapping ``(${VAR})[last()]``,
    but rejects composed selectors like ``div.${CLASS}`` where the variable is
    only a fragment.
    """
    candidate = locator.strip().lstrip("(")
    match = _VARIABLE_REF.match(candidate)
    if not match:
        return None
    return match.group(1)


def resolve_variable_value(
    name: str, variables: dict[str, str], _depth: int = 0
) -> str | None:
    """
    Look up a variable's literal value, following variable-to-variable chains.

    Returns ``None`` when the name is unknown (e.g. a keyword argument, or a
    value from a ``.py`` Variables file) or the chain is too deep/cyclic.
    """
    if _depth >= _MAX_RESOLUTION_DEPTH:
        return None
    value = variables.get(normalize_variable_name(name))
    if value is None:
        return None
    # If the value is itself exactly another variable reference, follow it.
    inner = _VARIABLE_REF.fullmatch(value.strip())
    if inner:
        return resolve_variable_value(inner.group(1), variables, _depth + 1)
    return value


class LocatorPrefixInference(NamedTuple):
    """Outcome of inferring a locator's strategy from a variable's value."""

    prefix: str | None
    """``"xpath"``/``"css"`` to apply, :data:`PREFIX_ALREADY_PRESENT` to emit the
    locator bare, or ``None`` when the value's shape decided nothing."""

    is_variable: bool
    """Whether the locator was a whole-selector variable reference at all."""

    resolved: bool
    """Whether that variable's value was actually found.

    This is what separates "we know the value and it's a plain identifier, so
    the default prefix is right" from "we have no idea what this holds, so
    guessing a prefix would silently break the locator".
    """


def infer_prefix_for_locator(
    locator: str, variables: dict[str, str]
) -> LocatorPrefixInference:
    """
    Decide the strategy prefix for a locator that references a variable.

    Args:
        locator: The raw locator argument text (e.g. ``${ROW}``, ``(${ROW})[last()]``).
        variables: Mapping from :func:`collect_variables`.

    Returns:
        A :class:`LocatorPrefixInference` describing what could be determined.
    """
    name = _leading_variable(locator)
    if name is None:
        return LocatorPrefixInference(None, is_variable=False, resolved=False)

    value = resolve_variable_value(name, variables)
    if value is None:
        return LocatorPrefixInference(None, is_variable=True, resolved=False)

    return LocatorPrefixInference(
        infer_prefix_from_value(value), is_variable=True, resolved=True
    )
