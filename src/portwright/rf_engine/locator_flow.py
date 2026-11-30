"""Which values reach a SeleniumLibrary locator from somewhere else.

A locator is often written away from the call that uses it: in a variable, a
list or dictionary, an argument default, or as a literal passed to the suite's
own keyword. Only the call is converted, so such a value would reach Browser
library in SeleniumLibrary's syntax. This module finds where values are used:

* a variable used only as a locator may have its definition rewritten;
* a keyword argument used only as a locator (directly, or by passing it on to
  another such argument) may have literal values rewritten at the calls.

Anything used as text as well, or not seen in use at all, stays as written and
is left open where it is defined, if it looks like a locator: it may be
ordinary text. With the whole project analysed (``--project-root``), uses in
other files count; otherwise only the file's own.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from robot.api import get_model
from robot.api.parsing import ModelVisitor

from .arguments import CannotConvert, bind
from .keyword_mappings import KEYWORD_MAPPINGS
from .keyword_names import KeywordNames, normalize_keyword
from .locator_converter import explicit_strategy
from .nested_calls import convert_nested_calls, runs_keywords

LOCATOR = 1
TEXT = 2

#: A cell that is one variable, possibly indexed (``${L}[0]``, ``${L.k}``).
WHOLE_VARIABLE = re.compile(r"^[$@&]\{([^{}]+)\}(\[[^\]]*\])*$")
_ANY = re.compile(r"[$@&%]\{([^{}]+)\}")
_DEFINING = {
    normalize_keyword(name)
    for name in (
        "Set Variable",
        "Set Test Variable",
        "Set Task Variable",
        "Set Suite Variable",
        "Set Global Variable",
        "Set Local Variable",
        "Create List",
        "Create Dictionary",
    )
}


#: Unsupported keywords whose first argument is an element locator (SeleniumLibrary
#: 6.9.0); its value is still a locator when the call is rewritten by hand.
_UNSUPPORTED_WITH_LOCATOR = frozenset(
    {
        "Assign Id To Element",
        "Click Element At Coordinates",
        "Cover Element",
        "Drag And Drop Across Frames",
        "Element Attribute Value Should Be",
        "Element Should Be Focused",
        "Frame Should Contain",
        "Get CSS Property Value",
        "Get Dom Attribute",
        "Get Element Size",
        "Get Horizontal Position",
        "Get List Items",
        "Get Property",
        "Get Table Cell",
        "Get Vertical Position",
        "Get WebElement",
        "Get WebElements",
        "List Should Have No Selections",
        "Mouse Down",
        "Mouse Down On Image",
        "Mouse Down On Link",
        "Mouse Out",
        "Mouse Up",
        "Open Context Menu",
        "Page Should Contain Button",
        "Page Should Contain Checkbox",
        "Page Should Contain Image",
        "Page Should Contain Link",
        "Page Should Contain List",
        "Page Should Contain Radio Button",
        "Page Should Contain Textfield",
        "Page Should Not Contain Button",
        "Page Should Not Contain Checkbox",
        "Page Should Not Contain Image",
        "Page Should Not Contain Link",
        "Page Should Not Contain List",
        "Page Should Not Contain Radio Button",
        "Page Should Not Contain Textfield",
        "Select All From List",
        "Simulate Event",
        "Table Cell Should Contain",
        "Table Column Should Contain",
        "Table Footer Should Contain",
        "Table Header Should Contain",
        "Table Row Should Contain",
        "Table Should Contain",
        "Unselect All From List",
        "Unselect From List By Index",
        "Unselect From List By Label",
        "Unselect From List By Value",
    }
)


def variable_key(name: str) -> str:
    """``${My_Var}``, ``${myvar}[0]`` and ``${MY VAR.k}`` are one variable."""
    match = _ANY.search(name)
    inner = match.group(1) if match else name
    inner = inner.split(".")[0].split("[")[0]
    return inner.strip().lower().replace("_", "").replace(" ", "")


def defined_values(keyword: str, args: list[str]) -> tuple[str | None, list[str]]:
    """For a BuiltIn call that defines a variable: its name and values."""
    key = normalize_keyword(keyword.rpartition(".")[2])
    if key in (normalize_keyword("Create List"), normalize_keyword("Set Variable")):
        return None, args  # the name is the assignment
    if key == normalize_keyword("Create Dictionary"):
        return None, [a.partition("=")[2] for a in args if "=" in a]
    if key in _DEFINING and args:
        return args[0], args[1:]
    return None, []


@dataclass
class LocatorUses:
    """How variables and keyword arguments are used, by normalized name."""

    variables: dict[str, int] = field(default_factory=dict)
    #: keyword -> argument position -> use flags
    params: dict[str, dict[int, int]] = field(default_factory=dict)
    #: keyword -> argument names, in order
    keywords: dict[str, list[str]] = field(default_factory=dict)
    #: variables with a definition that looks like a SeleniumLibrary locator
    locator_definitions: set[str] = field(default_factory=set)
    whole_project: bool = False
    #: some file calls Select Frame (SeleniumLibrary's page text checks then
    #: may find text in a frame that Browser library's do not search)
    selects_frames: bool = False

    def variable_is_locator(self, name: str) -> bool:
        return self.variables.get(variable_key(name)) == LOCATOR

    def rewritten(self, name: str) -> bool:
        """Is this variable's definition rewritten to a Browser library selector?"""
        key = variable_key(name)
        return key in self.locator_definitions and self.variable_is_locator(name)

    def locator_positions(self, keyword: str) -> set[int]:
        flags = self.params.get(normalize_keyword(keyword), {})
        return {position for position, f in flags.items() if f == LOCATOR}

    def is_user_keyword(self, keyword: str) -> bool:
        return normalize_keyword(keyword) in self.keywords

    def use_of(self, name: str) -> str:
        """Where a variable is used, in words, for a TODO."""
        scope = "the project" if self.whole_project else "this file"
        flags = self.variables.get(variable_key(name), 0)
        if flags & TEXT:
            return f"also used as text in {scope}"
        return f"not used as a locator in {scope}"


def _locator_names(canonical: str) -> tuple[str, ...]:
    mapping = KEYWORD_MAPPINGS.get(canonical, {})
    default = ("locator",) if mapping.get("convert_locator") else ()
    return tuple(mapping.get("locators", default))


class _Walker(ModelVisitor):
    """One pass over a model, recording uses against the previous pass's
    argument classification."""

    def __init__(self, uses: LocatorUses, previous: LocatorUses) -> None:
        self.uses = uses
        self.previous = previous
        self.names = KeywordNames()
        self.keyword: str | None = None
        self.arguments: list[str] = []

    # definitions ------------------------------------------------------------

    def visit_Keyword(self, node: Any) -> None:  # noqa: N802
        name = normalize_keyword(str(node.name))
        arguments: list[str] = []
        for statement in node.body:
            if type(statement).__name__ == "Arguments":
                for cell in statement.values:
                    variable, _, default = str(cell).partition("=")
                    arguments.append(variable_key(variable))
                    if default and explicit_strategy(default):
                        self.uses.locator_definitions.add(
                            f"{name}#{len(arguments) - 1}"
                        )
        self.uses.keywords[name] = arguments
        self.keyword, self.arguments = name, arguments
        self.generic_visit(node)
        self.keyword, self.arguments = None, []

    def visit_Variable(self, node: Any) -> None:  # noqa: N802
        values = [str(v) for v in node.value]
        if str(node.name).startswith("&"):
            values = [v.partition("=")[2] for v in values]
        self._defines(str(node.name), values)

    def visit_Var(self, node: Any) -> None:  # noqa: N802
        self._defines(str(node.name), [str(v) for v in node.value])

    def _defines(self, name: str, values: Iterable[str]) -> None:
        if any(explicit_strategy(v) for v in values):
            self.uses.locator_definitions.add(variable_key(name))

    # uses -------------------------------------------------------------------

    def visit_KeywordCall(self, node: Any) -> None:  # noqa: N802
        keyword = str(node.keyword or "")
        args = [str(a) for a in node.args]
        variable, values = defined_values(keyword, args)
        targets = [variable] if variable else [str(a) for a in node.assign]
        for target in targets:
            self._defines(target, values)
        if values:
            # a definition, not a use: the variables in its values are text
            for value in values:
                self._record(value, TEXT)
            return
        self._call(keyword, args)

    def visit_Setup(self, node: Any) -> None:  # noqa: N802
        if node.name:
            self._call(str(node.name), [str(a) for a in node.args])

    visit_Teardown = visit_Setup
    visit_SuiteSetup = visit_Setup
    visit_SuiteTeardown = visit_Setup
    visit_TestSetup = visit_Setup
    visit_TestTeardown = visit_Setup

    def visit_For(self, node: Any) -> None:  # noqa: N802
        # FOR … IN @{LIST}: the items reach whatever the loop variable does,
        # which is not followed here; counting them as text leaves a TODO at
        # the definition rather than a silent SeleniumLibrary locator
        for value in node.header.values:
            self._record(str(value), TEXT)
        self.generic_visit(node)

    def visit_ReturnStatement(self, node: Any) -> None:  # noqa: N802
        for value in node.values:
            self._record(str(value), TEXT)

    def _call(self, keyword: str, args: list[str]) -> None:
        if runs_keywords(keyword):

            def inner(name: str, call_args: list[str]) -> list[str]:
                self._call(name, call_args)
                return [name, *call_args]

            convert_nested_calls(keyword, args, inner)
            return
        canonical = self.names.resolve(keyword)
        if canonical is not None:
            self._selenium_call(canonical, args)
            return
        key = normalize_keyword(keyword)
        if key in self.previous.keywords:
            positions = self.previous.locator_positions(keyword)
            names = self.previous.keywords[key]
            for position, cell in enumerate(args):
                named, separator, value = cell.partition("=")
                key = named.strip().lower().replace("_", "").replace(" ", "")
                if separator and key in names:
                    position, cell = names.index(key), value
                self._record(cell, LOCATOR if position in positions else TEXT)
            return
        for cell in args:
            self._record(cell, TEXT)

    def _selenium_call(self, canonical: str, args: list[str]) -> None:
        if canonical == "Select Frame":
            self.uses.selects_frames = True
            if args:
                self._record(args[0], LOCATOR)
            return
        if canonical not in KEYWORD_MAPPINGS:
            # commented out, to be rewritten by hand with its locator
            if canonical in _UNSUPPORTED_WITH_LOCATOR:
                for position, cell in enumerate(args):
                    named, separator, value = cell.partition("=")
                    if separator and named in ("locator", "target"):
                        self._record(value, LOCATOR)
                    elif position == 0 and not separator:
                        self._record(cell, LOCATOR)
            return
        try:
            bound = bind(canonical, args)
        except CannotConvert:
            return
        locators = _locator_names(canonical)
        for position, cell in enumerate(args):
            name = bound.name_of(cell, position)
            value = bound.values.get(name, cell) if name in locators else cell
            self._record(value, LOCATOR if name in locators else TEXT)

    def _record(self, cell: str, flag: int) -> None:
        whole = WHOLE_VARIABLE.match(cell.strip())
        if flag == LOCATOR and not whole:
            return  # a literal, or a fragment of a composed selector
        for match in [whole] if whole else _ANY.finditer(cell):
            assert match is not None
            key = variable_key(match.group(0))
            if self.keyword is not None and key in self.arguments:
                flags = self.uses.params.setdefault(self.keyword, {})
                position = self.arguments.index(key)
                flags[position] = flags.get(position, 0) | flag
            else:
                self.uses.variables[key] = self.uses.variables.get(key, 0) | flag


_LIBRARIES = ("BuiltIn", "Collections", "String", "OperatingSystem", "DateTime")
_library_keywords: set[str] = set()


def is_library_keyword(name: str) -> bool:
    """A keyword of Robot Framework's standard libraries: not the suite's own,
    and not one that takes a locator. Read from the library modules, which
    works on every Robot Framework version this package allows."""
    if not _library_keywords:
        import importlib

        for library in _LIBRARIES:
            module = importlib.import_module(f"robot.libraries.{library}")
            holder = getattr(module, library, module)
            _library_keywords.update(
                normalize_keyword(attr)
                for attr in dir(holder)
                if not attr.startswith("_") and callable(getattr(holder, attr, None))
            )
    prefix, dot, bare = name.strip().rpartition(".")
    if dot and prefix.strip() in _LIBRARIES:
        return True
    return normalize_keyword(name) in _library_keywords


def analyze(models: list[Any], whole_project: bool = False) -> LocatorUses:
    """Uses across these models. A keyword argument is a locator argument when
    every use is one, including passing it on to another locator argument, so
    this repeats until that classification no longer changes."""
    previous = LocatorUses()
    for _ in range(10):
        uses = LocatorUses(whole_project=whole_project)
        for model in models:
            _Walker(uses, previous).visit(model)
        if uses.params == previous.params and uses.keywords == previous.keywords:
            return uses
        previous = uses
    return previous


_SKIPPED_FOLDERS = {".git", ".venv", "venv", "node_modules", "__pycache__"}
_BROWSER_ONLY = re.compile(r"^Library\s{2,}Browser\b", re.MULTILINE)
_SELENIUM = re.compile(r"^Library\s{2,}SeleniumLibrary\b", re.MULTILINE)


def project_models(root: Path) -> list[Any]:
    """Every Robot Framework file of the suite under ``root``, parsed.

    Files already converted (they import Browser library and not
    SeleniumLibrary, wherever they were written) are left out: their calls are
    no longer SeleniumLibrary's, so they would make a locator look like text.
    """
    models = []
    for path in sorted(root.rglob("*")):
        if path.suffix not in (".robot", ".resource") or not path.is_file():
            continue
        if _SKIPPED_FOLDERS & set(path.relative_to(root).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
            if _BROWSER_ONLY.search(text) and not _SELENIUM.search(text):
                continue
            models.append(get_model(path))
        except Exception:  # noqa: BLE001 - an unreadable file adds no uses
            continue
    return models
