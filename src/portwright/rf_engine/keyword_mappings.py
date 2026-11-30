"""
Keyword mappings from SeleniumLibrary to Browser library.

This module contains the comprehensive mapping table for converting
SeleniumLibrary keywords to their Browser library equivalents.
"""

import re
from collections.abc import Callable
from typing import Any, TypedDict

from .arguments import CannotConvert
from .locator_converter import escape_xpath_value, is_none_locator


class KeywordMapping(TypedDict, total=False):
    """
    Mapping configuration for a single keyword transformation.

    Fields:
        new_keyword: The Browser library keyword name (string or callable that returns string based on args)
        convert_locator: Whether the first argument is a locator to convert
        transform_args: Optional function to transform arguments
        requires_expansion: Whether this keyword expands to multiple keywords
        requires_manual_review: Whether this keyword needs manual verification after conversion
        notes: Human-readable notes about the conversion
        uses: SeleniumLibrary arguments passed, in this order, to new_keyword and
            transform_args (``*name`` for the extra positional ones). Default: the
            required ones. A given argument the mapping neither uses nor names
            leaves the call open, unless it has its default value.
        named: SeleniumLibrary argument -> Browser library argument, written as
            ``name=value`` after the others when given
        locators: SeleniumLibrary arguments that are locators. Default:
            ``locator`` when convert_locator is set.
        tags: The element types SeleniumLibrary looks for with ``locator``
            (``Click Link``: link), which decide what an unprefixed locator matches
    """

    new_keyword: str | Callable[[list[str]], str]
    convert_locator: bool
    uses: tuple[str, ...]
    named: dict[str, str]
    locators: tuple[str, ...]
    tags: tuple[str, ...]
    transform_args: Any  # Callable[[list[str]], list[str]]
    requires_expansion: bool
    requires_manual_review: bool
    notes: str


# DOM properties that should use Get Property instead of Get Attribute
# Based on research: Selenium's get_attribute() returns both properties and attributes,
# but Browser library strictly separates them.
DOM_PROPERTIES = {
    # Element identification
    "tagName",  # Element tag (e.g., "DIV", "H1")
    # Content properties
    "innerHTML",  # Inner HTML content
    "outerHTML",  # Outer HTML including element
    "textContent",  # Text content of node and descendants
    "innerText",  # Rendered text (respects CSS visibility)
    # Form element state (live values)
    "value",  # Current value of input/textarea/select
    "checked",  # Current checked state (boolean)
    "selected",  # Current selected state (boolean)
    "disabled",  # Current disabled state (boolean)
    "readOnly",  # Current readonly state (boolean)
    "indeterminate",  # Checkbox indeterminate state
    "selectedIndex",  # Currently selected index in select
    # Layout and dimensions
    "clientHeight",
    "clientWidth",
    "offsetHeight",
    "offsetWidth",
    "offsetLeft",
    "offsetTop",
    "scrollHeight",
    "scrollWidth",
    "scrollTop",
    "scrollLeft",
    # Class properties
    "className",  # Current class string (use for full class string)
    "childElementCount",  # Number of child elements
}

#: Selenium's key names (``selenium.webdriver.common.keys.Keys``) -> Playwright's.
#: SeleniumLibrary treats a part of ``Press Keys`` as a key only if Selenium has
#: it (after the aliases CTRL and ESC); any other text is typed. ``None``: no
#: Playwright equivalent, so the call is left open.
SELENIUM_KEYS: dict[str, str | None] = {
    "ADD": "NumpadAdd",
    "ALT": "Alt",
    "ARROW_DOWN": "ArrowDown",
    "ARROW_LEFT": "ArrowLeft",
    "ARROW_RIGHT": "ArrowRight",
    "ARROW_UP": "ArrowUp",
    "BACKSPACE": "Backspace",
    "BACK_SPACE": "Backspace",
    "CANCEL": None,
    "CLEAR": None,
    "COMMAND": "Meta",
    "CONTROL": "Control",
    "DECIMAL": "NumpadDecimal",
    "DELETE": "Delete",
    "DIVIDE": "NumpadDivide",
    "DOWN": "ArrowDown",
    "END": "End",
    "ENTER": "Enter",
    "EQUALS": "Equal",
    "ESCAPE": "Escape",
    **{f"F{n}": f"F{n}" for n in range(1, 13)},
    "HELP": None,
    "HOME": "Home",
    "INSERT": "Insert",
    "LEFT": "ArrowLeft",
    "LEFT_ALT": "AltLeft",
    "LEFT_COMMAND": "MetaLeft",
    "LEFT_CONTROL": "ControlLeft",
    "LEFT_META": "MetaLeft",
    "LEFT_OPTION": "AltLeft",
    "LEFT_SHIFT": "ShiftLeft",
    "META": "Meta",
    "MULTIPLY": "NumpadMultiply",
    "NULL": None,
    **{f"NUMPAD{n}": f"Numpad{n}" for n in range(10)},
    "PAGE_DOWN": "PageDown",
    "PAGE_UP": "PageUp",
    "PAUSE": None,
    "RETURN": "Enter",
    "RIGHT": "ArrowRight",
    "RIGHT_ALT": "AltRight",
    "RIGHT_CONTROL": "ControlRight",
    "RIGHT_META": "MetaRight",
    "RIGHT_OPTION": "AltRight",
    "RIGHT_SHIFT": "ShiftRight",
    "SEMICOLON": "Semicolon",
    "SEPARATOR": None,
    "SHIFT": "Shift",
    "SPACE": "Space",
    "SUBTRACT": "NumpadSubtract",
    "TAB": "Tab",
    "UP": "ArrowUp",
    "ZENKAKU_HANKAKU": None,
}

_KEY_ALIASES = {"CTRL": "CONTROL", "ESC": "ESCAPE"}

#: ``Press Key    locator    \\13``: SeleniumLibrary's ASCII codes with a key of their own.
_ASCII_KEYS = {
    0: "NULL",
    8: "BACK_SPACE",
    9: "TAB",
    10: "RETURN",
    13: "ENTER",
    24: "CANCEL",
    27: "ESCAPE",
    32: "SPACE",
    42: "MULTIPLY",
    43: "ADD",
    44: "SEPARATOR",
    45: "SUBTRACT",
    56: "DECIMAL",
    57: "DIVIDE",
    59: "SEMICOLON",
    61: "EQUALS",
    127: "DELETE",
}


def _playwright_key(name: str) -> str:
    key = SELENIUM_KEYS[name]
    if key is None:
        raise CannotConvert(f"key '{name}' has no Playwright equivalent")
    return key


def _typed(text: str, held: list[str]) -> list[str]:
    """Keys that type ``text`` one character at a time, with ``held`` keys down."""
    if any(marker in text for marker in ("${", "@{", "&{", "%{", "\\")):
        raise CannotConvert(f"keys '{text}' hold a variable or an escape")
    out = []
    for char in text:
        if not " " <= char <= "~":
            raise CannotConvert(f"character '{char}' cannot be pressed as a key")
        if not held:
            out.append(char)
        elif char.isalpha():
            # Playwright types "a" for Shift+a; a key code gets the modifiers
            shift = ["Shift"] if char.isupper() and "Shift" not in held else []
            out.append("+".join([*held, *shift, f"Key{char.upper()}"]))
        elif char.isdigit() and "Shift" not in held:
            out.append("+".join([*held, f"Digit{char}"]))
        else:
            raise CannotConvert(f"'{char}' with {'+'.join(held)} cannot be converted")
    return out


def _split_keys(key: str) -> list[str]:
    """SeleniumLibrary's split on ``+``: a ``+`` that starts a part is text."""
    parts, part = [], ""
    for char in key:
        if char == "+" and part:
            parts.append(part)
            part = ""
        else:
            part += char
    parts.append(part)
    return parts


def press_keys_sequence(keys: list[str]) -> list[str]:
    """SeleniumLibrary ``Press Keys`` keys as Playwright key presses.

    Each argument is one press: Selenium key names are held down, other text is
    typed, and everything is released at the end of the argument.

    >>> press_keys_sequence(["xy", "CTRL+a", "ALT+ARROW_DOWN", "RETURN"])
    ['x', 'y', 'Control+KeyA', 'Alt+ArrowDown', 'Enter']
    """
    if not keys:
        raise CannotConvert("no keys are given")
    out: list[str] = []
    for key in keys:
        held: list[str] = []
        pending = False
        for part in _split_keys(key):
            name = _KEY_ALIASES.get(part, part)
            if name in SELENIUM_KEYS:
                held.append(_playwright_key(name))
                pending = True
            else:
                out += _typed(part, held)
                pending = False
        if pending:
            out.append("+".join(held))
    return out


def _transform_press_keys(args: list[str]) -> list[str]:
    """``Press Keys    locator    *keys``; a ``None`` locator presses on the page.

    Browser library's ``Keyboard Key`` takes one key, so several presses
    without an element are left open.
    """
    locator, keys = args[0] if args else "None", press_keys_sequence(args[1:])
    if is_none_locator(locator):
        if len(keys) != 1:
            raise CannotConvert("several keys without an element")
        return ["press", keys[0]]
    return [locator, *keys]


def _transform_press_key(args: list[str]) -> list[str]:
    """``Press Key    locator    key``: one character, text, or ``\\code``."""
    locator, key = args
    # as written in the file: RF reads \\13 as \13
    if key.startswith("\\\\") and key[2:].isdigit():
        code = int(key[2:])
        if code in _ASCII_KEYS:
            return [locator, _playwright_key(_ASCII_KEYS[code])]
        return [locator, *_typed(chr(code), [])]
    return [locator, *_typed(key, [])]


#: Modifier names ``Click Element`` accepts, as Playwright spells them.
_MODIFIERS = {
    "CTRL": "Control",
    "CONTROL": "Control",
    "ALT": "Alt",
    "SHIFT": "Shift",
    "META": "Meta",
    "COMMAND": "Meta",
}


def _click(args: list[str]) -> str:
    return "Click With Options" if len(args) > 1 else "Click"


def _transform_click(args: list[str]) -> list[str]:
    """``Click Element    locator    modifier=CTRL+SHIFT``."""
    if len(args) < 2:
        return args
    modifiers = []
    for name in args[1].split("+"):
        modifier = _MODIFIERS.get(name.strip().upper())
        if modifier is None:
            raise CannotConvert(f"modifier '{args[1]}' cannot be converted")
        modifiers.append(modifier)
    return [args[0], "left", *modifiers]


def _clean_dict_access(arg: str) -> str:
    """
    Clean dictionary access syntax in Robot Framework variables.

    Fixes common issues where dictionary access has unnecessary quotes around
    variable names inside brackets.

    Examples:
        '${month_map['${month_year}[1]']}' → '${month_map[${month_year}[1]]}'
        '${dict['string_key']}' → '${dict["string_key"]}' (string keys keep quotes)
        '${dict[0]}' → keeps as is (numeric keys)

    Args:
        arg: Argument string that may contain dictionary access

    Returns:
        Cleaned argument with proper dictionary access syntax
    """

    # Fix single-quoted inner variables/keys: ${dict['...']}
    def replace_single_quoted(match: re.Match[str]) -> str:
        outer = match.group(1)
        inner = match.group(2)
        # If inner starts with $, it's a variable - remove quotes and add $
        if inner.startswith("$"):
            inner_clean = inner.lstrip("$")
            return f"${{{outer}[${inner_clean}]}}"
        # Otherwise it's a string key - keep quotes
        return f"${{{outer}['{inner}']}}"

    arg = re.sub(r"\${([^}]+)\['([^']*)'?\]}", replace_single_quoted, arg)

    # Fix double-quoted inner variables/keys: ${dict["..."]}
    def replace_double_quoted(match: re.Match[str]) -> str:
        outer = match.group(1)
        inner = match.group(2)
        # If inner starts with $, it's a variable - remove quotes and add $
        if inner.startswith("$"):
            inner_clean = inner.lstrip("$")
            return f"${{{outer}[${inner_clean}]}}"
        # Otherwise it's a string key - keep quotes
        return f'${{{outer}["{inner}"]}}'

    arg = re.sub(r'\${([^}]+)\["([^"]*)"\?\]}', replace_double_quoted, arg)

    return arg


#: A bare number, optionally fractional — the one timeout shape that needs a unit.
_BARE_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")


def normalize_timeout(value: str) -> str:
    """
    Ensure a timeout value carries an explicit time unit.

    SeleniumLibrary treats a bare number as seconds; Browser library wants an
    explicit RF time string. Anything already carrying a unit, or containing a
    variable we can't evaluate, is passed through untouched.

    Examples:
        >>> normalize_timeout("10")
        '10s'
        >>> normalize_timeout("10s")
        '10s'
        >>> normalize_timeout("1 min")
        '1 min'
        >>> normalize_timeout("${TIMEOUT}")
        '${TIMEOUT}'
    """
    stripped = value.strip()
    if _BARE_NUMBER.match(stripped):
        return f"{stripped}s"
    return value


def _make_wait_transformer(default_state: str) -> Callable[[list[str]], list[str]]:
    """``Wait Until …    locator`` as ``Wait For Elements State    selector    state``.

    Timeout and message are carried over by the mapping's ``named``: Browser
    library calls SeleniumLibrary's ``error`` ``message``.
    """

    def transform(args: list[str]) -> list[str]:
        return [args[0], default_state]

    return transform


def _transform_input_text(args: list[str]) -> list[str]:
    """``Input Text    locator    text    clear=False`` types after what is there.

    Browser library's ``Type Text … clear=False`` types before it instead, so
    that form is left open.
    """
    if len(args) > 2:
        raise CannotConvert(f"'clear={args[2]}' is not converted")
    return args


def _select_options(attribute: str) -> Callable[[list[str]], list[str]]:
    """``Select From List By …    locator    *values`` as ``Select Options By``."""

    def transform(args: list[str]) -> list[str]:
        if len(args) < 2:
            raise CannotConvert("no option is given")
        return [
            _clean_dict_access(args[0]),
            attribute,
            *(_clean_dict_access(a) for a in args[1:]),
        ]

    return transform


def _transform_page_should_contain_element(args: list[str]) -> list[str]:
    """Present in the page, visible or not; with ``limit``, exactly that many."""
    if len(args) > 1:
        return [args[0], "==", args[1]]
    return [args[0], ">", "0"]


def page_text(text: str) -> str:
    """SeleniumLibrary's text search (``is_text_present``): the page's text,
    hidden text included, contains this, case-sensitive. ``//*[contains(…)]``
    has a match exactly when the root element does, and the root is one
    element, so Browser library's strict mode never trips over it.
    """
    return f"xpath=/html[contains(., {escape_xpath_value(text)})]"


#: SeleniumLibrary's ``is_element_enabled``: enabled and not readonly.
_ENABLED = "value & enabled and not value & readonly"
_DISABLED = "value & disabled or value & readonly"

#: Selenium's ``WebElement.submit()``: the submit event, then the form's own
#: submit unless a handler prevented it (no submit button is clicked).
_SUBMIT = (
    "(form) => { const e = new Event('submit', {bubbles: true, cancelable: true}); "
    "if (form.dispatchEvent(e)) HTMLFormElement.prototype.submit.call(form) }"
)


def _visible(selector: str) -> str:
    """SeleniumLibrary reads an element's text as Selenium shows it: a hidden
    element has none. Browser library returns its text all the same, so a
    positive text check only looks at visible elements."""
    return f"{selector} >> visible=true"


def _transform_input_password(args: list[str]) -> list[str]:
    """``Input Password`` as ``Fill Secret``, which takes the secret only as a
    variable reference (``$name``, ``%NAME``) so it is never logged. A literal
    password is already in the test file: ``Fill Text``."""
    if len(args) > 2:
        raise CannotConvert(f"'clear={args[2]}' is not converted")
    locator, password = args
    whole = re.fullmatch(r"([$%])\{([\w ]+)\}", password.strip())
    if whole:
        return [locator, f"{whole.group(1)}{whole.group(2).replace(' ', '_')}"]
    if "{" in password:
        raise CannotConvert(f"password '{password}' is not one variable")
    return [locator, password]


def _input_password(args: list[str]) -> str:
    return "Fill Secret" if args[1].startswith(("$", "%")) else "Fill Text"


def _radio_group(group: str, checked: bool = True) -> str:
    name = group.replace("\\", "\\\\").replace('"', '\\"')
    return f'css=input[type="radio"][name="{name}"]' + (":checked" if checked else "")


#: SeleniumLibrary's Get Selected List Label/Value: fails when nothing is selected.
_SOME_SELECTED = "len(value) > 0"


# Comprehensive keyword mappings: SeleniumLibrary → Browser library
KEYWORD_MAPPINGS: dict[str, KeywordMapping] = {
    # ===== Browser Management =====
    "Close Browser": {
        "new_keyword": "Close Browser",
        "convert_locator": False,
        "notes": "Direct mapping, same keyword name",
    },
    "Close All Browsers": {
        "new_keyword": "Close Browser",
        "convert_locator": False,
        "transform_args": lambda args: ["ALL"],
        "notes": "Close every browser; Close Browser alone closes the current one",
    },
    "Get Location": {
        "new_keyword": "Get Url",
        "convert_locator": False,
        "notes": "Get current page URL",
    },
    "Get Title": {
        "new_keyword": "Get Title",
        "convert_locator": False,
        "notes": "Direct mapping, returns page title",
    },
    "Go To": {
        "new_keyword": "Go To",
        "convert_locator": False,
        "notes": "Navigate to URL",
    },
    "Go Back": {
        "new_keyword": "Go Back",
        "convert_locator": False,
        "notes": "Browser back navigation",
    },
    "Reload Page": {
        "new_keyword": "Reload",
        "convert_locator": False,
        "notes": "Reload current page",
    },
    # ===== Form Input Keywords =====
    "Input Text": {
        "new_keyword": "Fill Text",
        "convert_locator": True,
        "uses": ("locator", "text", "clear"),
        "transform_args": _transform_input_text,
        "notes": "Fill text into input field",
    },
    "Clear Element Text": {
        "new_keyword": "Clear Text",
        "convert_locator": True,
        "notes": "Clear text from input field",
    },
    "Press Key": {
        "new_keyword": "Press Keys",
        "convert_locator": True,
        "transform_args": _transform_press_key,
        "notes": "Press a key, or type text, on an element; \\\\13-style codes become key names",
    },
    "Press Keys": {
        # SeleniumLibrary's `None` locator means "send to whatever has focus".
        # That has no selector at all in Browser library — it's the page-level
        # Keyboard Key keyword — so the two forms map to different keywords.
        "new_keyword": lambda args: (
            "Keyboard Key" if args and is_none_locator(args[0]) else "Press Keys"
        ),
        "convert_locator": True,
        "uses": ("locator", "*keys"),
        "transform_args": _transform_press_keys,
        "notes": "Press keyboard keys - converts Selenium key names (ARROW_LEFT) to Playwright names (ArrowLeft); a None locator becomes page-level Keyboard Key",
    },
    # ===== Click Actions =====
    "Click Element": {
        "new_keyword": _click,
        "uses": ("locator", "modifier"),
        "transform_args": _transform_click,
        "convert_locator": True,
        "notes": "Click on element",
    },
    "Click Button": {
        "tags": ("input", "button"),
        "new_keyword": _click,
        "uses": ("locator", "modifier"),
        "transform_args": _transform_click,
        "convert_locator": True,
        "notes": "Click button element",
    },
    "Click Link": {
        "tags": ("link",),
        "new_keyword": _click,
        "uses": ("locator", "modifier"),
        "transform_args": _transform_click,
        "convert_locator": True,
        "notes": "Click link element",
    },
    "Click Image": {
        "tags": ("image", "input"),
        "new_keyword": _click,
        "uses": ("locator", "modifier"),
        "transform_args": _transform_click,
        "convert_locator": True,
        "notes": "Click image element",
    },
    "Double Click Element": {
        "new_keyword": "Click With Options",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "clickCount=2"] if len(args) > 0 else []
        ),
        "notes": "Double click using Click With Options keyword",
    },
    # ===== Selection Keywords =====
    "Select From List By Value": {
        "tags": ("list",),
        "new_keyword": "Select Options By",
        "convert_locator": True,
        "uses": ("locator", "*values"),
        "transform_args": _select_options("value"),
        "notes": "Select dropdown by value",
    },
    "Select From List By Label": {
        "tags": ("list",),
        "new_keyword": "Select Options By",
        "convert_locator": True,
        "uses": ("locator", "*labels"),
        "transform_args": _select_options("label"),
        "notes": "Select dropdown by label",
    },
    "Select From List By Index": {
        "tags": ("list",),
        "new_keyword": "Select Options By",
        "convert_locator": True,
        "uses": ("locator", "*indexes"),
        "transform_args": _select_options("index"),
        "notes": "Select dropdown by index",
    },
    "Select Checkbox": {
        "tags": ("checkbox",),
        "new_keyword": "Check Checkbox",
        "convert_locator": True,
        "notes": "Check a checkbox",
    },
    "Unselect Checkbox": {
        "tags": ("checkbox",),
        "new_keyword": "Uncheck Checkbox",
        "convert_locator": True,
        "notes": "Uncheck a checkbox",
    },
    "Select Radio Button": {
        "new_keyword": "Check Checkbox",
        "convert_locator": False,
        "transform_args": lambda args: [
            "xpath=//input[@type='radio' and @name="
            f"{escape_xpath_value(args[0])} and (@value={escape_xpath_value(args[1])}"
            f" or @id={escape_xpath_value(args[1])})]"
        ],
        "notes": "SeleniumLibrary's radio button match: a radio input of the group whose value or id is the value",
    },
    "Submit Form": {
        "tags": ("form",),
        "new_keyword": "Evaluate JavaScript",
        "convert_locator": True,
        "uses": ("locator",),
        "transform_args": lambda args: [
            args[0] if args else "css=form >> nth=0",
            _SUBMIT,
        ],
        "notes": "Submit the form as Selenium does: the submit event, then the form's submit; without a locator the first form",
    },
    # ===== Get Element Attributes =====
    "Get Text": {
        "new_keyword": "Get Text",
        "convert_locator": True,
        "notes": "Get visible text from element",
    },
    "Get Value": {
        "new_keyword": "Get Property",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "value"] if len(args) > 0 else [],
        "notes": "Get element value property",
    },
    "Get Element Attribute": {
        "new_keyword": lambda args: (
            "Get Property"
            if len(args) > 1 and args[1] in DOM_PROPERTIES
            else "Get Attribute"
        ),
        "convert_locator": True,
        "notes": "Get element attribute or property - automatically selects Get Property for DOM properties (tagName, innerHTML, value, etc.) and Get Attribute for HTML attributes (id, class, data-*, etc.)",
    },
    # ===== Wait Keywords =====
    "Wait Until Element Is Visible": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Elements State",
        "convert_locator": True,
        "transform_args": _make_wait_transformer("visible"),
        "notes": "Wait for element to be visible",
    },
    "Wait Until Element Is Not Visible": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Elements State",
        "convert_locator": True,
        "transform_args": _make_wait_transformer("hidden"),
        "notes": "Wait for element to be hidden",
    },
    "Wait Until Element Is Enabled": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": True,
        "transform_args": lambda args: [
            "Element States",
            args[0],
            "validate",
            _ENABLED,
        ],
        "notes": "Wait for the element to be enabled and not readonly, as SeleniumLibrary does",
    },
    "Wait Until Page Contains": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Elements State",
        "convert_locator": False,
        "transform_args": lambda args: [page_text(args[0]), "attached"],
        "notes": "Wait until the page's text, hidden text included, contains the text",
    },
    "Wait Until Page Contains Element": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Elements State",
        "convert_locator": True,
        # "attached" is correct here — this source keyword is explicitly
        # presence-only. Note that attached does not imply interactable.
        "transform_args": _make_wait_transformer("attached"),
        "notes": "Wait for element to exist in DOM",
    },
    "Wait Until Page Does Not Contain Element": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Elements State",
        "convert_locator": True,
        "transform_args": _make_wait_transformer("detached"),
        "notes": "Wait for element to be removed from DOM",
    },
    "Wait Until Page Does Not Contain": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Elements State",
        "convert_locator": False,
        "transform_args": lambda args: [page_text(args[0]), "detached"],
        "notes": "Wait until the page's text, hidden text included, no longer contains the text",
    },
    # ===== Assertion Keywords =====
    "Page Should Contain": {
        "new_keyword": "Get Element Count",
        "convert_locator": False,
        "transform_args": lambda args: [page_text(args[0]), "==", "1"],
        "notes": "The page's text, hidden text included, contains the text (SeleniumLibrary also searches frames)",
    },
    "Page Should Contain Element": {
        "named": {"message": "message"},
        "new_keyword": "Get Element Count",
        "convert_locator": True,
        "uses": ("locator", "limit"),
        "transform_args": _transform_page_should_contain_element,
        "notes": "The element is in the page, visible or not; with limit, exactly that many",
    },
    "Element Should Be Visible": {
        "named": {"message": "message"},
        "new_keyword": "Get Element States",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "*=", "visible"] if len(args) > 0 else []
        ),
        "notes": "Assert element is visible",
    },
    "Element Should Not Be Visible": {
        "named": {"message": "message"},
        "new_keyword": "Get Element States",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "not contains", "visible"] if len(args) > 0 else []
        ),
        "notes": "Assert element is not visible",
    },
    "Element Should Be Enabled": {
        "new_keyword": "Get Element States",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "validate", _ENABLED],
        "notes": "Enabled and not readonly, as SeleniumLibrary checks",
    },
    "Element Should Be Disabled": {
        "new_keyword": "Get Element States",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "validate", _DISABLED],
        "notes": "Disabled or readonly, as SeleniumLibrary checks",
    },
    "Element Text Should Be": {
        "named": {"message": "message"},
        "new_keyword": "Get Text",
        "convert_locator": True,
        "transform_args": lambda args: [_visible(args[0]), "==", args[1]],
        "notes": "Visible element's text equals value (a hidden element has no text in SeleniumLibrary)",
    },
    "Element Should Contain": {
        "named": {"message": "message"},
        "new_keyword": "Get Text",
        "convert_locator": True,
        "transform_args": lambda args: [_visible(args[0]), "*=", args[1]],
        "notes": "Visible element's text contains substring (a hidden element has no text in SeleniumLibrary)",
    },
    "Element Should Not Contain": {
        "named": {"message": "message"},
        "new_keyword": "Get Text",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "not contains", args[1]] if len(args) >= 2 else args
        ),
        "notes": "Assert element text does not contain substring",
    },
    "Element Text Should Not Be": {
        "named": {"message": "message"},
        "new_keyword": "Get Text",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "!=", args[1]] if len(args) >= 2 else args
        ),
        "notes": "Assert element text does not equal value",
    },
    "Page Should Not Contain": {
        "new_keyword": "Get Element Count",
        "convert_locator": False,
        "transform_args": lambda args: [page_text(args[0]), "==", "0"],
        "notes": "The page's text, hidden text included, does not contain the text (SeleniumLibrary also searches frames)",
    },
    "Page Should Not Contain Element": {
        "named": {"message": "message"},
        "new_keyword": "Get Element Count",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "==", "0"] if len(args) > 0 else [],
        "notes": "Assert element does not exist on page",
    },
    "Location Should Be": {
        "named": {"message": "message"},
        "new_keyword": "Get Url",
        "convert_locator": False,
        "transform_args": lambda args: ["==", args[0]],
        "notes": "Assert the URL equals a value",
    },
    "Location Should Contain": {
        "named": {"message": "message"},
        "new_keyword": "Get Url",
        "convert_locator": False,
        "transform_args": lambda args: ["*=", args[0]],
        "notes": "Assert the URL contains a value",
    },
    "Title Should Be": {
        "named": {"message": "message"},
        "new_keyword": "Get Title",
        "convert_locator": False,
        "transform_args": lambda args: ["==", args[0]] if len(args) > 0 else [],
        "notes": "Assert page title equals value",
    },
    "Textarea Should Contain": {
        "tags": ("text area",),
        "named": {"message": "message"},
        "new_keyword": "Get Property",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "value", "*=", args[1]] if len(args) >= 2 else args
        ),
        "notes": "Assert textarea value contains substring",
    },
    "Textarea Value Should Be": {
        "tags": ("text area",),
        "named": {"message": "message"},
        "new_keyword": "Get Property",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "value", "==", args[1]] if len(args) >= 2 else args
        ),
        "notes": "Assert textarea value equals text",
    },
    "Textfield Should Contain": {
        "tags": ("text field",),
        "named": {"message": "message"},
        "new_keyword": "Get Property",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "value", "*=", args[1]] if len(args) >= 2 else args
        ),
        "notes": "Assert text input value contains substring",
    },
    "Textfield Value Should Be": {
        "tags": ("text field",),
        "named": {"message": "message"},
        "new_keyword": "Get Property",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], "value", "==", args[1]] if len(args) >= 2 else args
        ),
        "notes": "Assert text input value equals text",
    },
    # ===== Selection Assertion Keywords =====
    "List Selection Should Be": {
        "new_keyword": "Get Selected Options",
        "convert_locator": True,
        "uses": ("locator", "*expected"),
        "requires_expansion": True,
        "notes": "Expanded by the transformer: the selected labels or the selected values must equal the expected ones",
    },
    # ===== Screenshot Keywords =====
    "Capture Page Screenshot": {
        "new_keyword": "Take Screenshot",
        "convert_locator": False,
        "uses": ("filename",),
        "notes": "Take screenshot of current page",
    },
    "Capture Element Screenshot": {
        "new_keyword": "Take Screenshot",
        "convert_locator": True,
        "uses": ("locator", "filename"),
        "transform_args": lambda args: (
            [f"filename={args[1]}", f"selector={args[0]}"]
            if len(args) >= 2
            else [f"selector={args[0]}"] if len(args) == 1 else []
        ),
        "notes": "Take screenshot of specific element - filename first, then selector (parameter order swapped from SeleniumLibrary)",
    },
    # ===== Mouse Actions =====
    "Mouse Over": {
        "new_keyword": "Hover",
        "convert_locator": True,
        "notes": "Hover over element",
    },
    "Drag And Drop": {
        "new_keyword": "Drag And Drop",
        "convert_locator": True,
        "locators": ("locator", "target"),
        "notes": "Drag source element and drop onto target element - both locators need conversion",
    },
    "Scroll Element Into View": {
        "new_keyword": "Scroll To Element",
        "convert_locator": True,
        "notes": "Scroll element into viewport",
    },
    "Drag And Drop By Offset": {
        "new_keyword": "Drag And Drop Relative To",
        "convert_locator": True,
        "transform_args": lambda args: (
            [args[0], args[1], args[2]] if len(args) >= 3 else args
        ),
        "notes": "Drag element and drop at relative offset position (x, y coordinates from center)",
    },
    # ===== Execute JavaScript =====
    "Execute JavaScript": {
        "new_keyword": "Evaluate JavaScript",
        "convert_locator": False,
        "uses": ("*code",),
        "requires_manual_review": True,
        "transform_args": lambda args: (
            ["${None}", f"() => {args[0].replace('return ', '')}"]
            if len(args) > 0 and args[0].strip().startswith("return ")
            else ["${None}"] + list(args)
        ),
        "notes": "Execute JavaScript in page context - ${None} parameter required, return statements converted to arrow functions. WARNING: Complex JavaScript with multiple returns, ARGUMENTS parameter, or return statements in strings may need manual review.",
    },
    # ===== Pass-through Keywords (Same name in Browser library, but need locator conversion) =====
    "Get Element Count": {
        "new_keyword": "Get Element Count",
        "convert_locator": True,
        "notes": "Same keyword in Browser library, but locators need conversion",
    },
    # ===== Converted from the former unsupported list (PR 4b) =====
    "Input Password": {
        "new_keyword": _input_password,
        "convert_locator": True,
        "uses": ("locator", "password", "clear"),
        "transform_args": _transform_input_password,
        "notes": "Fill Secret with the password variable, so it is not logged; a literal password: Fill Text",
    },
    "Checkbox Should Be Selected": {
        "tags": ("checkbox",),
        "new_keyword": "Get Checkbox State",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "==", "checked"],
        "notes": "Checkbox is checked",
    },
    "Checkbox Should Not Be Selected": {
        "tags": ("checkbox",),
        "new_keyword": "Get Checkbox State",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "==", "unchecked"],
        "notes": "Checkbox is not checked",
    },
    "Radio Button Should Be Set To": {
        "new_keyword": "Get Property",
        "convert_locator": False,
        "transform_args": lambda args: [_radio_group(args[0]), "value", "==", args[1]],
        "notes": "The checked radio button of the group has this value (none checked fails)",
    },
    "Radio Button Should Not Be Selected": {
        "new_keyword": "Get Element Count",
        "convert_locator": False,
        "transform_args": lambda args: [_radio_group(args[0]), "==", "0"],
        "notes": "No radio button of the group is checked",
    },
    "Wait Until Location Contains": {
        "named": {"timeout": "timeout", "message": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": False,
        "transform_args": lambda args: ["Url", "*=", args[0]],
        "notes": "Wait until the URL contains the text",
    },
    "Wait Until Location Is": {
        "named": {"timeout": "timeout", "message": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": False,
        "transform_args": lambda args: ["Url", "==", args[0]],
        "notes": "Wait until the URL is the text",
    },
    "Wait Until Location Is Not": {
        "named": {"timeout": "timeout", "message": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": False,
        "transform_args": lambda args: ["Url", "!=", args[0]],
        "notes": "Wait until the URL is not the text",
    },
    "Wait Until Location Does Not Contain": {
        "named": {"timeout": "timeout", "message": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": False,
        "transform_args": lambda args: ["Url", "not contains", args[0]],
        "notes": "Wait until the URL does not contain the text",
    },
    "Wait Until Element Contains": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": True,
        "transform_args": lambda args: ["Text", _visible(args[0]), "*=", args[1]],
        "notes": "Wait until the visible element's text contains the text",
    },
    "Wait Until Element Does Not Contain": {
        "named": {"timeout": "timeout", "error": "message"},
        "new_keyword": "Wait For Condition",
        "convert_locator": True,
        "transform_args": lambda args: ["Text", args[0], "not contains", args[1]],
        "notes": "Wait until the element's text does not contain the text",
    },
    "Get Selected List Labels": {
        "tags": ("list",),
        "new_keyword": "Get Selected Options",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "label"],
        "notes": "Labels of the selected options (empty when none is selected)",
    },
    "Get Selected List Values": {
        "tags": ("list",),
        "new_keyword": "Get Selected Options",
        "convert_locator": True,
        "transform_args": lambda args: [args[0], "value"],
        "notes": "Values of the selected options (empty when none is selected)",
    },
    "Get Selected List Label": {
        "tags": ("list",),
        "new_keyword": "Get Selected Options",
        "convert_locator": True,
        "requires_expansion": True,
        "transform_args": lambda args: [args[0], "label", "validate", _SOME_SELECTED],
        "notes": "Expanded by the transformer: the first selected option's label",
    },
    "Get Selected List Value": {
        "tags": ("list",),
        "new_keyword": "Get Selected Options",
        "convert_locator": True,
        "requires_expansion": True,
        "transform_args": lambda args: [args[0], "value", "validate", _SOME_SELECTED],
        "notes": "Expanded by the transformer: the first selected option's value",
    },
    "Choose File": {
        "tags": ("file upload",),
        "new_keyword": "Upload File By Selector",
        "convert_locator": True,
        "notes": "Set the file of a file input",
    },
    "Set Focus To Element": {
        "new_keyword": "Focus",
        "convert_locator": True,
        "notes": "Focus the element",
    },
    "Set Window Size": {
        "new_keyword": "Set Viewport Size",
        "convert_locator": False,
        "uses": ("width", "height", "inner"),
        "requires_manual_review": True,
        "transform_args": lambda args: args[:2],
        "notes": "SeleniumLibrary sets the window's outer size unless inner=True; Browser library sets the page's viewport",
    },
}


# Keywords that are known but not directly convertible
# These will be commented out with explanatory notes
UNSUPPORTED_KEYWORDS = {
    "Alert Should Be Present": "Alert handling is automatic in Browser library. Use 'Handle Future Dialogs' keyword.",
    "Handle Alert": "Use 'Handle Future Dialogs' keyword before triggering the alert.",
    "Get Window Handles": "Window/tab handling differs. Use 'Switch Page' keyword in Browser library.",
    "Switch Window": "Use 'Switch Page' keyword to switch between pages/tabs.",
    "Close Window": "Use 'Close Page' keyword in Browser library.",
    "Maximize Browser Window": "Use 'Set Viewport Size' keyword to control window size.",
    "Get Window Size": "Use 'Get Viewport Size' keyword in Browser library.",
    "Set Screenshot Directory": "Use Take Screenshot keyword's 'filename' argument with full path.",
    "Add Cookie": "Cookies are managed differently. See Browser library cookie keywords.",
    "Get Cookie": "Use Browser library's cookie management keywords.",
    "Delete All Cookies": "Use Browser library's cookie management keywords.",
    "Set Selenium Speed": "Browser library doesn't have a global speed setting. Use 'Set Browser Timeout' or add delays with 'Sleep' keyword.",
    "Get Window Identifiers": "Window/tab handling differs. Use 'Get Page Ids' keyword in Browser library.",
    "Mouse Down": "Requires two keywords: First 'Hover locator' to position mouse, then 'Mouse Button down' to press button. Example: Hover id=element | Mouse Button down",
    "Mouse Up": "Requires two keywords: 'Mouse Button up' to release button. Typically used after Mouse Down for drag operations. Example: Mouse Button up",
    # HIGH PRIORITY - Common keywords with helpful migration guidance
    "Execute Javascript": "Similar to 'Execute JavaScript' (with capital S). Browser library uses 'Evaluate JavaScript'. Complex JavaScript may require manual review.",
    "Get Source": "Use Browser library's 'Get Page Source' keyword to get HTML content.",
    "Page Should Contain Button": "Check button exists. Use: Get Element Count button == 1 or target specific button with selector",
    "Page Should Contain Link": "Check link exists. Use: Get Element Count a == 1 or target specific link with selector",
    "Page Should Contain Textfield": "Check input exists. Use: Get Element Count input[type='text'] == 1",
    "Page Should Contain Image": "Check image exists. Use: Get Element Count img == 1 or target specific image",
    "Page Should Contain Checkbox": "Check checkbox exists. Use: Get Element Count input[type='checkbox'] == 1",
    "Page Should Not Contain Button": "Check button doesn't exist. Use: Get Element Count button == 0",
    "Page Should Not Contain Link": "Check link doesn't exist. Use: Get Element Count a == 0",
    "Element Should Be Focused": "Assert element has focus. Use: Get Element States *= focused",
    "Get Horizontal Position": "Get element x-coordinate. Use: Get BoundingBox selector then extract x value",
    "Get Vertical Position": "Get element y-coordinate. Use: Get BoundingBox selector then extract y value",
    # MEDIUM PRIORITY - Less common, generic guidance
    "Click Element At Coordinates": "Not commonly used. Manual conversion required.",
    "Get Element Size": "Not commonly used. Use Get BoundingBox for element dimensions.",
    "Set Window Position": "Not commonly used. Manual conversion required.",
    "Select All From List": "Multi-select operation. Manual conversion required.",
    "Unselect From List By Label": "Multi-select operation. Manual conversion required.",
    "Unselect From List By Value": "Multi-select operation. Manual conversion required.",
    "Unselect From List By Index": "Multi-select operation. Manual conversion required.",
    "Unselect All From List": "Multi-select operation. Manual conversion required.",
    "Get List Items": "Get dropdown options. Manual conversion required.",
    "Table Cell Should Contain": "Table testing. Manual conversion required.",
    "Table Should Contain": "Table testing. Manual conversion required.",
    "Get Table Cell": "Table testing. Manual conversion required.",
    "Mouse Out": "Mouse action. Manual conversion required.",
    "Open Context Menu": "Right-click menu. Manual conversion required.",
    "Execute Async Javascript": "Async JavaScript execution. Manual conversion required.",
    "Input Text Into Alert": "Alert interaction. Manual conversion required.",
    "Alert Should Not Be Present": "Alert assertion. Manual conversion required.",
    "Get Cookies": "Cookie management. Use Browser library cookie keywords.",
    "Delete Cookie": "Cookie management. Use Browser library cookie keywords.",
    "Minimize Browser Window": "Window state. Manual conversion required.",
    "Print Page As Pdf": "PDF export. Browser library supports PDF export.",
    # LOW PRIORITY - Rarely used, minimal guidance
    "Add Location Strategy": "Rarely used. Manual conversion required if needed.",
    "Assign Id To Element": "Rarely used. Manual conversion required if needed.",
    "Cover Element": "Rarely used. Manual conversion required if needed.",
    "Create Webdriver": "Low-level, rarely used. Manual conversion required if needed.",
    "Current Frame Should Contain": "Frame testing. Frames handled differently in Playwright.",
    "Current Frame Should Not Contain": "Frame testing. Frames handled differently in Playwright.",
    "Element Attribute Value Should Be": "Use Get Attribute or Get Property with assertion operator.",
    "Frame Should Contain": "Frame testing. Frames handled differently in Playwright.",
    "Get Action Chain Delay": "Rarely used. Manual conversion required if needed.",
    "Get All Links": "Rarely used. Manual conversion required if needed.",
    "Get Browser Aliases": "Internal. Rarely used.",
    "Get Browser Ids": "Internal. Rarely used.",
    "Get Dom Attribute": "Use Get Attribute keyword.",
    "Get Locations": "Rarely used. Manual conversion required if needed.",
    "Get Property": "Use Browser library's Get Property keyword.",
    "Get Selenium Implicit Wait": "Selenium-specific. Not applicable.",
    "Get Selenium Page Load Timeout": "Selenium-specific. Not applicable.",
    "Get Selenium Speed": "Selenium-specific. Not applicable.",
    "Get Selenium Timeout": "Selenium-specific. Not applicable.",
    "Get Session Id": "Internal. Rarely used.",
    "Get WebElement": "Low-level. Rarely used.",
    "Get WebElements": "Low-level. Rarely used.",
    "Get Window Names": "Window management. Use Get Page Ids.",
    "Get Window Position": "Rarely used. Manual conversion required if needed.",
    "Get Window Titles": "Window management. Use Get Title.",
    "List Should Have No Selections": "Uncommon. Manual conversion required if needed.",
    "Log Location": "Debugging. Use Log keyword with Get Url.",
    "Log Source": "Debugging. Use Log keyword with Get Page Source.",
    "Log Title": "Debugging. Use Log keyword with Get Title.",
    "Mouse Down On Image": "Specific variant. Use Hover + Mouse Button down.",
    "Mouse Down On Link": "Specific variant. Use Hover + Mouse Button down.",
    "Page Should Contain List": "Specific check. Use Get Element Count.",
    "Page Should Contain Radio Button": "Specific check. Use Get Element Count input[type='radio'].",
    "Page Should Not Contain Checkbox": "Uncommon. Use Get Element Count == 0.",
    "Page Should Not Contain Image": "Uncommon. Use Get Element Count img == 0.",
    "Page Should Not Contain List": "Uncommon. Use Get Element Count.",
    "Page Should Not Contain Radio Button": "Uncommon. Use Get Element Count == 0.",
    "Page Should Not Contain Textfield": "Uncommon. Use Get Element Count == 0.",
    "Register Keyword To Run On Failure": "Meta keyword. Manual conversion required if needed.",
    "Remove Location Strategy": "Rarely used. Manual conversion required if needed.",
    "Set Action Chain Delay": "Advanced. Manual conversion required if needed.",
    "Set Browser Implicit Wait": "Selenium-specific. Use Set Browser Timeout.",
    "Set Selenium Implicit Wait": "Selenium-specific. Not applicable.",
    "Set Selenium Page Load Timeout": "Selenium-specific. Not applicable.",
    "Set Selenium Timeout": "Selenium-specific. Not applicable.",
    "Simulate Event": "Low-level. Manual conversion required if needed.",
    "Table Column Should Contain": "Advanced table testing. Manual conversion required if needed.",
    "Table Footer Should Contain": "Advanced table testing. Manual conversion required if needed.",
    "Table Header Should Contain": "Advanced table testing. Manual conversion required if needed.",
    "Table Row Should Contain": "Advanced table testing. Manual conversion required if needed.",
    "Wait For Condition": "Generic waiter. Manual conversion required if needed.",
    "Wait For Expected Condition": "Selenium-specific. Not applicable.",
    "Drag And Drop Across Frames": "Frame handling differs. Use 'Drag And Drop' with >>> selectors.",
    "Get CSS Property Value": "Use 'Get Style' keyword in Browser library.",
    "Switch Browser": "Browser library's browser ids are not SeleniumLibrary's index or alias: use 'Switch Browser' with the id 'New Browser' returns.",
}
