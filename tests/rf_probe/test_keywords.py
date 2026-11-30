"""Every SeleniumLibrary keyword is converted with all its arguments, or open."""

import pytest

from .known_failures import KEYWORDS, MESSAGES
from .support import (
    SELENIUM,
    Converted,
    binding_problem,
    calls,
    convert_body,
    known,
    normalize,
)

pytestmark = pytest.mark.unit

FORMS = ("required", "positional", "named")

#: Arguments that do not change what a step does or checks.
IGNORABLE = {"loglevel"}

#: The text a failing check reports: losing it does not change what is checked.
MESSAGE = {"message", "error"}


def arguments(keyword: dict, form: str) -> dict[str, str]:
    """Given values by argument name, as they are written in the call."""
    given: dict[str, str] = {}
    for arg in keyword["args"]:
        name, kind = arg["name"], arg["kind"]
        value = "id:argLocator" if name == "locator" else f"arg_{name}"
        if kind == "VAR_POSITIONAL":
            # RF does not allow positional arguments after named ones
            if form != "named":
                given[name + "#1"] = "vararg_1"
                given[name + "#2"] = "vararg_2"
        elif kind == "VAR_NAMED":
            continue
        elif form == "required" and not arg["required"]:
            continue
        elif form == "named" or kind == "NAMED_ONLY":
            given[name] = f"{name}={value}"
        else:
            given[name] = value
    return given


CASES = [
    f"{keyword['name']} [{form}]"
    for keyword in sorted(SELENIUM.values(), key=lambda k: k["name"])
    for form in FORMS
]


def converted(case_id: str) -> tuple[dict[str, str], Converted, str]:
    name, form = case_id[:-1].split(" [")
    given = arguments(SELENIUM[normalize(name)], form)
    result = convert_body("    " + "    ".join([name, *given.values()]))
    written = "\n".join("    ".join([c.name, *c.args]) for c in calls(result.code))
    if name == "Select Frame":
        # becomes part of the locators that follow; alone, only the scope comment
        written = result.code
    return given, result, written


def lost(given: dict[str, str], written: str) -> set[str]:
    # text typed as key presses is one cell, or one Keyboard Key call, per character
    joined = written.replace("    ", "") + "".join(
        line.rpartition("    ")[2]
        for line in written.splitlines()
        if line.startswith("Keyboard Key    press    ")
    )
    return {
        arg
        for arg, value in given.items()
        if value.split("=", 1)[-1].removeprefix("id:") not in written
        and value.split("=", 1)[-1] not in joined
    }


@pytest.mark.parametrize("case_id", [known(c, KEYWORDS) for c in CASES])
def test_keyword_is_converted_or_open(case_id: str) -> None:
    given, result, written = converted(case_id)
    if result.open_items:
        return
    for call in calls(result.code):
        assert binding_problem(call) is None
    assert not lost(given, written) - IGNORABLE - MESSAGE, written


MESSAGE_CASES = [c for c in CASES if MESSAGE & set(converted(c)[0])]


@pytest.mark.parametrize("case_id", [known(c, MESSAGES) for c in MESSAGE_CASES])
def test_failure_message_is_kept_or_open(case_id: str) -> None:
    given, result, written = converted(case_id)
    assert result.open_items or not lost(given, written) & MESSAGE, written
