"""
Convert SeleniumLibrary locator formats to Browser library locator formats.

This module handles the conversion of locator strategies used in SeleniumLibrary
to the equivalent formats expected by the Browser library (Playwright-based).
"""

import re

from .arguments import CannotConvert
from .variable_resolver import PREFIX_ALREADY_PRESENT, infer_prefix_for_locator

#: How SeleniumLibrary spells "no locator — send to whatever has focus".
_NONE_LOCATORS = frozenset({"none", "${none}", "", "${empty}"})


def is_none_locator(locator: str) -> bool:
    """Is this SeleniumLibrary's "no element" locator sentinel?

    Such a locator must never be given a strategy prefix — ``id=None`` is not a
    selector, it is a locator that can never match anything.
    """
    return locator.strip().lower() in _NONE_LOCATORS


def _looks_like_xpath(locator: str) -> bool:
    """Does this literal open like an XPath expression?

    Covers the plain (``//div``, ``/html``) and the parenthesised-for-indexing
    (``(//div)[1]``) forms.
    """
    stripped = locator.strip().lstrip("(")
    return stripped.startswith(("//", "/", ".//"))


class LocatorNotConverted(CannotConvert):
    """A locator that has no faithful Browser library form."""


#: SeleniumLibrary's strategies (``ElementFinder``), compared caseless and
#: spaceless as it does. Those without a Browser library form are left open.
_STRATEGIES = {
    "identifier": "identifier",
    "id": "id",
    "name": "name",
    "xpath": "xpath",
    "dom": None,
    "link": "link",
    "partiallink": "partial link",
    "css": "css",
    "class": "class",
    "jquery": None,
    "sizzle": None,
    "tag": "tag",
    "sclocator": None,
    "data": "data",
}

#: The attributes SeleniumLibrary's default strategy compares, by tag. It also
#: compares ``@src``/``@href`` with the value appended to the current page's
#: URL; that cannot be known before the run, so it is left out (the converted
#: locator matches fewer elements, never more).
_KEY_ATTRS = {
    None: ["@id", "@name"],
    "a": ["@id", "@name", "@href", "normalize-space(descendant-or-self::text())"],
    "img": ["@id", "@name", "@src", "@alt"],
    "input": ["@id", "@name", "@value", "@src"],
    "button": [
        "@id",
        "@name",
        "@value",
        "normalize-space(descendant-or-self::text())",
    ],
}

_TEXT_FIELD_TYPES = [
    "date",
    "datetime-local",
    "email",
    "month",
    "number",
    "password",
    "search",
    "tel",
    "text",
    "time",
    "url",
    "week",
    "file",
]

#: SeleniumLibrary's element types (``_get_tag_and_constraints``).
_TAGS: dict[str, tuple[str, dict[str, str | list[str]]]] = {
    "link": ("a", {}),
    "partial link": ("a", {}),
    "image": ("img", {}),
    "list": ("select", {}),
    "radio button": ("input", {"type": "radio"}),
    "checkbox": ("input", {"type": "checkbox"}),
    "text field": ("input", {"type": _TEXT_FIELD_TYPES}),
    "file upload": ("input", {"type": "file"}),
    "text area": ("textarea", {}),
}

_SIMPLE_NAME = re.compile(r"^[\w-]+$")
_STRATEGY_WORD = re.compile(r"^[A-Za-z][A-Za-z ]*$")


def escape_xpath_value(value: str) -> str:
    """A string literal for XPath, as SeleniumLibrary writes it."""
    if '"' in value and "'" in value:
        parts = value.split("'")
        return "concat('" + "', \"'\", '".join(parts) + "')"
    if "'" in value:
        return f'"{value}"'
    return f"'{value}'"


def _css_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _tag_and_constraints(
    tag: str | None,
) -> tuple[str | None, dict[str, str | list[str]]]:
    if tag is None:
        return None, {}
    return _TAGS.get(tag.lower(), (tag.lower(), {}))


def default_xpath(
    criteria: str, tags: tuple[str, ...] = (), key_attrs: list[str] | None = None
) -> str:
    """SeleniumLibrary's default strategy as one XPath (``_find_by_default``).

    With several element types (``Click Button``: input, then button) the
    alternatives are joined; Browser library's strict mode then fails where
    both exist, instead of picking the first as SeleniumLibrary does.
    """
    value = escape_xpath_value(criteria)
    paths = []
    for tag in tags or (None,):
        name, constraints = _tag_and_constraints(tag)
        attrs = key_attrs or _KEY_ATTRS.get(name, _KEY_ATTRS[None])
        conditions = [
            (
                f"@{attr}[" + " or ".join(f". = '{v}'" for v in wanted) + "]"
                if isinstance(wanted, list)
                else f"@{attr}='{wanted}'"
            )
            for attr, wanted in constraints.items()
        ]
        conditions.append("(" + " or ".join(f"{a}={value}" for a in attrs) + ")")
        paths.append(f"//{name or '*'}[{' and '.join(conditions)}]")
    return " | ".join(paths)


def explicit_strategy(value: str) -> str | None:
    """The SeleniumLibrary strategy a value names before ``:`` or ``=``, if
    any: such a value is a locator, or text that only looks like one.

    >>> explicit_strategy("id:login"), explicit_strategy("Note: call back")
    ('id', None)
    >>> explicit_strategy("//a"), explicit_strategy("Partial Link=Save")
    (None, 'partiallink')
    """
    indexes = [i for i in (value.find("="), value.find(":")) if i != -1]
    if not indexes or re.match(r"\(*//", value):
        return None
    key = value[: min(indexes)].strip().lower().replace(" ", "")
    return key if key in _STRATEGIES else None


def _split_strategy(locator: str) -> tuple[str | None, str]:
    """SeleniumLibrary's ``_parse_locator``: the first ``=`` or ``:`` ends the
    strategy, if what precedes it names one."""
    if re.match(r"\(*//", locator):
        return "xpath", locator
    indexes = [i for i in (locator.find("="), locator.find(":")) if i != -1]
    if not indexes:
        return None, locator
    index = min(indexes)
    prefix = locator[:index].strip()
    key = prefix.lower().replace(" ", "")
    if key in _STRATEGIES:
        strategy = _STRATEGIES[key]
        if strategy is None:
            raise LocatorNotConverted(
                f"locator strategy '{prefix}' has no Browser library equivalent"
            )
        return strategy, locator[index + 1 :].lstrip()
    if _STRATEGY_WORD.match(prefix):
        # SeleniumLibrary reads it as an id or name, unless the suite added a
        # strategy of that name (Add Location Strategy): it cannot be told here.
        raise LocatorNotConverted(f"'{prefix}' is not a known locator strategy")
    return None, locator


def convert_selenium_locator(
    locator: str,
    default_prefix: str | None = None,
    variables: dict[str, str] | None = None,
    tags: tuple[str, ...] = (),
) -> str:
    """
    Convert a SeleniumLibrary locator to a Browser library selector that finds
    the same elements; raises :class:`LocatorNotConverted` when none does.

    Args:
        locator: SeleniumLibrary locator string
        default_prefix: Strategy for a locator without one. ``None`` (the
            default) matches as SeleniumLibrary does: by id or name, and for the
            element types in ``tags`` also by their own attributes.
        variables: Known variable values (see :mod:`.variable_resolver`). When
            a locator is a bare variable reference, its *value* decides the
            strategy. An unknown value is emitted bare rather than guessed.
        tags: The element types the keyword looks for (``Click Link``: link),
            in SeleniumLibrary's terms.

    Examples:
        >>> convert_selenium_locator("id:username")
        'id=username'
        >>> convert_selenium_locator("name:email")
        '[name="email"]'
        >>> convert_selenium_locator("CSS = div.login")
        'css=div.login'
        >>> convert_selenium_locator("link:Click here")
        'css=a:text-is("Click here")'
        >>> convert_selenium_locator("submit_btn")
        "xpath=//*[(@id='submit_btn' or @name='submit_btn')]"
        >>> convert_selenium_locator("send", tags=("link",))
        "xpath=//a[(@id='send' or @name='send' or @href='send' or normalize-space(descendant-or-self::text())='send')]"
        >>> convert_selenium_locator("submit_btn", default_prefix="xpath")
        'xpath=submit_btn'
        >>> convert_selenium_locator("${ROW}", variables={"row": "//tr[1]"})
        'xpath=${ROW}'
        >>> convert_selenium_locator("${ROW}")
        '${ROW}'
    """
    if not isinstance(locator, str):
        return locator

    # SeleniumLibrary's "no element, use whatever has focus" sentinel. Prefixing
    # it would produce "id=None" — a locator that can never match.
    if is_none_locator(locator):
        return locator

    if " >> " in locator:
        # SeleniumLibrary chains on " >> " only before a strategy; Browser
        # library splits every one, so neither form carries over as it is.
        raise LocatorNotConverted("a locator with ' >> ' is not converted")

    strategy, value = _split_strategy(locator)
    if strategy is not None:
        return _convert_by_strategy(strategy, value, tags)

    # A bare variable reference tells us nothing by its spelling — decide from
    # the value it holds, if we know it.
    inference = infer_prefix_for_locator(locator, variables or {})
    if inference.is_variable:
        if inference.prefix == PREFIX_ALREADY_PRESENT:
            # The value already carries its own strategy; adding another would
            # produce e.g. "id=xpath=//div".
            return locator
        if inference.prefix:
            return f"{inference.prefix}={locator}"
        if not inference.resolved:
            # Unresolvable (keyword argument, .py Variables file, runtime
            # value): emit bare and let Browser library's own detection handle
            # it, rather than committing to a prefix that is probably wrong.
            return locator

    if _looks_like_xpath(locator):
        return f"xpath={locator}"
    if default_prefix:
        return f"{default_prefix}={locator}"
    return f"xpath={default_xpath(locator, tags)}"


def _convert_by_strategy(strategy: str, value: str, tags: tuple[str, ...]) -> str:
    """The Browser library selector for one SeleniumLibrary strategy."""
    match strategy:
        case "id":
            if re.search(r"[\s\"'\\]", value):
                return f"css=[id={_css_string(value)}]"
            return f"id={value}"
        case "name":
            return f"[name={_css_string(value)}]"
        case "identifier":
            return f"xpath={default_xpath(value, tags, ['@id', '@name'])}"
        case "css":
            return f"css={value}"
        case "xpath":
            return f"xpath={value}"
        case "link":
            # By.LINK_TEXT: links whose text is exactly this, case-sensitive
            return f"css=a:text-is({_css_string(value)})"
        case "partial link":
            # By.PARTIAL_LINK_TEXT: links whose text contains this, case-sensitive
            return f"css=a:text-matches({_css_string(re.escape(value))})"
        case "class":
            # By.CLASS_NAME takes one class; Selenium makes ".a b" of "a b"
            if not _SIMPLE_NAME.match(value):
                raise LocatorNotConverted(f"class '{value}' is not one class name")
            return f".{value}"
        case "tag":
            if not _SIMPLE_NAME.match(value):
                raise LocatorNotConverted(f"tag '{value}' is not a tag name")
            return value
        case _:  # data
            name, _, data_value = value.partition(":")
            if not name or not data_value:
                raise LocatorNotConverted(f"data locator '{value}' is malformed")
            return f"css=[data-{name}={_css_string(data_value)}]"


# Browser name mappings for Open Browser keyword
BROWSER_NAME_MAPPINGS = {
    "chrome": "chromium",
    "googlechrome": "chromium",
    "gc": "chromium",
    "headlesschrome": "chromium",
    "headlessfirefox": "firefox",
    "firefox": "firefox",
    "ff": "firefox",
    "edge": "chromium",  # Edge uses Chromium
    "msedge": "chromium",
    "safari": "webkit",
    "webkit": "webkit",
}


def convert_browser_name(browser: str) -> str:
    """
    Convert SeleniumLibrary browser name to Browser library browser type.

    Browser library supports: chromium, firefox, webkit

    Args:
        browser: SeleniumLibrary browser name (e.g., 'chrome', 'firefox')

    Returns:
        Browser library browser type

    Examples:
        >>> convert_browser_name("chrome")
        'chromium'
        >>> convert_browser_name("firefox")
        'firefox'
        >>> convert_browser_name("edge")
        'chromium'
        >>> convert_browser_name("headlesschrome")
        'chromium'
    """
    normalized = browser.lower().strip()
    return BROWSER_NAME_MAPPINGS.get(normalized, "chromium")  # Default to chromium
