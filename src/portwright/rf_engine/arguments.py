"""The arguments of a SeleniumLibrary call, bound as Robot Framework binds them.

A call can give an argument by position or as ``name=value``. Mappings used to
see the raw cells, so a named argument was read as the next positional one, or
passed to Browser library as plain text. Binding first gives every mapping the
same view, and shows which given arguments a mapping does not carry over.

Signatures are those of SeleniumLibrary 6.9.0, for the keywords that are
converted (``tests/unit/test_rf_arguments.py`` checks them against the
installed library).
"""

import re
from dataclasses import dataclass, field
from typing import NamedTuple

from robot.utils import timestr_to_secs


class Param(NamedTuple):
    name: str
    default: object = "REQUIRED"
    varargs: bool = False

    @property
    def required(self) -> bool:
        return self.default == "REQUIRED" and not self.varargs


SIGNATURES: dict[str, tuple[Param, ...]] = {
    # the library import: ``Library    SeleniumLibrary    …``
    "SeleniumLibrary": (
        Param("timeout", "5 seconds"),
        Param("implicit_wait", "0 seconds"),
        Param("run_on_failure", "Capture Page Screenshot"),
        Param("screenshot_root_directory", None),
        Param("plugins", None),
        Param("event_firing_webdriver", None),
        Param("page_load_timeout", "5 minutes"),
        Param("action_chain_delay", "0.25 seconds"),
        Param("language", None),
    ),
    "Input Password": (Param("locator"), Param("password"), Param("clear", True)),
    "Checkbox Should Be Selected": (Param("locator"),),
    "Checkbox Should Not Be Selected": (Param("locator"),),
    "Radio Button Should Be Set To": (Param("group_name"), Param("value")),
    "Radio Button Should Not Be Selected": (Param("group_name"),),
    "Wait Until Location Contains": (
        Param("expected"),
        Param("timeout", None),
        Param("message", None),
    ),
    "Wait Until Location Is": (
        Param("expected"),
        Param("timeout", None),
        Param("message", None),
    ),
    "Wait Until Location Is Not": (
        Param("location"),
        Param("timeout", None),
        Param("message", None),
    ),
    "Wait Until Location Does Not Contain": (
        Param("location"),
        Param("timeout", None),
        Param("message", None),
    ),
    "Wait Until Element Contains": (
        Param("locator"),
        Param("text"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Wait Until Element Does Not Contain": (
        Param("locator"),
        Param("text"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Get Selected List Label": (Param("locator"),),
    "Get Selected List Value": (Param("locator"),),
    "Get Selected List Labels": (Param("locator"),),
    "Get Selected List Values": (Param("locator"),),
    "Choose File": (Param("locator"), Param("file_path")),
    "Set Focus To Element": (Param("locator"),),
    "Set Window Size": (Param("width"), Param("height"), Param("inner", False)),
    "Capture Element Screenshot": (
        Param("locator"),
        Param("filename", "selenium-element-screenshot-{index}.png"),
    ),
    "Capture Page Screenshot": (Param("filename", "selenium-screenshot-{index}.png"),),
    "Clear Element Text": (Param("locator"),),
    "Click Button": (Param("locator"), Param("modifier", False)),
    "Click Element": (
        Param("locator"),
        Param("modifier", False),
        Param("action_chain", False),
    ),
    "Click Image": (Param("locator"), Param("modifier", False)),
    "Click Link": (Param("locator"), Param("modifier", False)),
    "Close All Browsers": (),
    "Close Browser": (),
    "Double Click Element": (Param("locator"),),
    "Drag And Drop": (Param("locator"), Param("target")),
    "Drag And Drop By Offset": (
        Param("locator"),
        Param("xoffset"),
        Param("yoffset"),
    ),
    "Element Should Be Disabled": (Param("locator"),),
    "Element Should Be Enabled": (Param("locator"),),
    "Element Should Be Visible": (Param("locator"), Param("message", None)),
    "Element Should Contain": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
        Param("ignore_case", False),
    ),
    "Element Should Not Be Visible": (Param("locator"), Param("message", None)),
    "Element Should Not Contain": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
        Param("ignore_case", False),
    ),
    "Element Text Should Be": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
        Param("ignore_case", False),
    ),
    "Element Text Should Not Be": (
        Param("locator"),
        Param("not_expected"),
        Param("message", None),
        Param("ignore_case", False),
    ),
    "Execute JavaScript": (Param("code", varargs=True),),
    "Get Element Attribute": (Param("locator"), Param("attribute")),
    "Get Element Count": (Param("locator"),),
    "Get Location": (),
    "Get Text": (Param("locator"),),
    "Get Title": (),
    "Get Value": (Param("locator"),),
    "Go Back": (),
    "Go To": (Param("url"),),
    "Input Text": (Param("locator"), Param("text"), Param("clear", True)),
    "List Selection Should Be": (Param("locator"), Param("expected", varargs=True)),
    "Location Should Be": (Param("url"), Param("message", None)),
    "Location Should Contain": (Param("expected"), Param("message", None)),
    "Mouse Over": (Param("locator"),),
    "Open Browser": (
        Param("url", None),
        Param("browser", "firefox"),
        Param("alias", None),
        Param("remote_url", False),
        Param("desired_capabilities", None),
        Param("ff_profile_dir", None),
        Param("options", None),
        Param("service_log_path", None),
        Param("executable_path", None),
        Param("service", None),
    ),
    "Page Should Contain": (Param("text"), Param("loglevel", "TRACE")),
    "Page Should Contain Element": (
        Param("locator"),
        Param("message", None),
        Param("loglevel", "TRACE"),
        Param("limit", None),
    ),
    "Page Should Not Contain": (Param("text"), Param("loglevel", "TRACE")),
    "Page Should Not Contain Element": (
        Param("locator"),
        Param("message", None),
        Param("loglevel", "TRACE"),
    ),
    "Press Key": (Param("locator"), Param("key")),
    "Press Keys": (Param("locator", None), Param("keys", varargs=True)),
    "Reload Page": (),
    "Scroll Element Into View": (Param("locator"),),
    "Select Checkbox": (Param("locator"),),
    "Select From List By Index": (Param("locator"), Param("indexes", varargs=True)),
    "Select From List By Label": (Param("locator"), Param("labels", varargs=True)),
    "Select From List By Value": (Param("locator"), Param("values", varargs=True)),
    "Select Radio Button": (Param("group_name"), Param("value")),
    "Submit Form": (Param("locator", None),),
    "Switch Browser": (Param("index_or_alias"),),
    "Textarea Should Contain": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
    ),
    "Textarea Value Should Be": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
    ),
    "Textfield Should Contain": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
    ),
    "Textfield Value Should Be": (
        Param("locator"),
        Param("expected"),
        Param("message", None),
    ),
    "Title Should Be": (Param("title"), Param("message", None)),
    "Unselect Checkbox": (Param("locator"),),
    "Wait Until Element Is Enabled": (
        Param("locator"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Wait Until Element Is Not Visible": (
        Param("locator"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Wait Until Element Is Visible": (
        Param("locator"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Wait Until Page Contains": (
        Param("text"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Wait Until Page Contains Element": (
        Param("locator"),
        Param("timeout", None),
        Param("error", None),
        Param("limit", None),
    ),
    "Wait Until Page Does Not Contain": (
        Param("text"),
        Param("timeout", None),
        Param("error", None),
    ),
    "Wait Until Page Does Not Contain Element": (
        Param("locator"),
        Param("timeout", None),
        Param("error", None),
        Param("limit", None),
    ),
}


class CannotConvert(Exception):
    """The call cannot be converted as written; the message says why."""


@dataclass
class Bound:
    """Given values by argument name; ``varargs`` holds the extra positional ones."""

    keyword: str
    values: dict[str, str] = field(default_factory=dict)
    varargs: list[str] = field(default_factory=list)

    def name_of(self, cell: str, position: int) -> str:
        """The argument a cell of the bound call gives (it bound without error)."""
        match = _NAMED.match(cell)
        params = [p for p in SIGNATURES[self.keyword] if not p.varargs]
        if match and match.group(1) in {p.name for p in params}:
            return match.group(1)
        return params[position].name if position < len(params) else "*"

    def given(self, name: str) -> str | None:
        """The value, unless it is missing or the same as the default."""
        value = self.values.get(name)
        if value is None:
            return None
        param = next(p for p in SIGNATURES[self.keyword] if p.name == name)
        return None if is_default(value, param.default) else value


_NAMED = re.compile(r"^([^=]+?)(?<!\\)=(.*)$", re.DOTALL)
_LIST_OR_DICT = re.compile(r"^[@&]\{.+\}$")
_FALSE = {"false", "no", "off", "0", "none", "", "${false}", "${none}", "${empty}"}
_TRUE = {"true", "yes", "on", "1", "${true}"}


def is_default(value: str, default: object) -> bool:
    """Whether a written value means the same as the default."""
    text = value.strip().lower()
    if default is None:
        return text in ("none", "${none}")
    if isinstance(default, bool):
        return text in (_TRUE if default else _FALSE)
    if isinstance(default, str) and default.endswith(("seconds", "minutes")):
        return _seconds(value) == _seconds(default)
    return value == default


def _seconds(value: str) -> float | None:
    try:
        return float(timestr_to_secs(value))
    except (ValueError, TypeError):
        return None


def truth(value: str) -> bool | None:
    """Robot Framework's reading of a boolean argument; ``None`` if not literal."""
    text = value.strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return None


def bind(keyword: str, args: list[str]) -> Bound:
    """Bind the cells of a call; raises :class:`CannotConvert` when RF could not,
    or when a list or dictionary variable hides how many values there are."""
    params = SIGNATURES[keyword]
    positional = [p for p in params if not p.varargs]
    varargs = next((p for p in params if p.varargs), None)
    names = {p.name for p in positional}
    bound = Bound(keyword)
    named_seen = False
    position = 0
    for cell in args:
        match = _NAMED.match(cell)
        if match and match.group(1) in names:
            name = match.group(1)
            if name in bound.values:
                raise CannotConvert(f"'{name}' is given twice")
            bound.values[name] = match.group(2)
            named_seen = True
            continue
        if named_seen:
            raise CannotConvert(f"'{cell}' is given after named arguments")
        if _LIST_OR_DICT.match(cell.strip()):
            if cell.strip().startswith("&") or position < len(positional):
                raise CannotConvert(f"'{cell}' may hold any number of arguments")
        if position < len(positional):
            bound.values[positional[position].name] = cell
            position += 1
        elif varargs is not None:
            bound.varargs.append(cell)
        else:
            raise CannotConvert(f"'{keyword}' takes {len(positional)} arguments")
    missing = [p.name for p in positional if p.required and p.name not in bound.values]
    if missing:
        raise CannotConvert(f"'{missing[0]}' is not given")
    return bound


#: Arguments that do not change what a step does or checks.
IGNORABLE = frozenset({"loglevel"})


def _as_written(default: object) -> str:
    if default is None or isinstance(default, bool):
        return "${" + str(default) + "}"
    return str(default)


def select(bound: Bound, uses: tuple[str, ...], named: dict[str, str]) -> list[str]:
    """The values of ``uses``, in order, for a mapping (``*name``: the extra ones).

    Trailing arguments that are not given are left out, and one that is not
    given before one that is takes its default. Raises :class:`CannotConvert`
    when a given argument is neither used nor named.
    """
    params = {p.name: p for p in SIGNATURES[bound.keyword]}
    used = {name.lstrip("*") for name in uses}
    for name, value in bound.values.items():
        if name in used or name in named or name in IGNORABLE:
            continue
        if bound.given(name) is not None:
            raise CannotConvert(f"'{name}={value}' is not converted")
    if bound.varargs and not any(name.startswith("*") for name in uses):
        raise CannotConvert(f"'{bound.varargs[0]}' is not converted")
    out: list[str] = []
    pending: list[str] = []
    for name in uses:
        if name.startswith("*"):
            if bound.varargs:
                out += [*pending, *bound.varargs]
                pending = []
            continue
        given = bound.given(name)
        if given is None:
            pending.append(_as_written(params[name].default))
        else:
            out += [*pending, given]
            pending = []
    return out
