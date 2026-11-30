"""Shared by the probe tests: convert a snippet, judge what came out."""

import json
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from robot.api import get_model
from robot.api.parsing import ModelVisitor
from robot.libraries.BuiltIn import BuiltIn

from portwright.rf_engine.advisory_detector import ADVISORY_PATTERN_TYPES
from portwright.rf_engine.transformer import RobotFrameworkTransformer

DATA = Path(__file__).parent / "data"

#: Advisories say "converted, worth a look" and do not excuse a wrong conversion.
#: ``rf_manual_review`` does: the reader must check it before the step counts.
NOT_OPEN = ADVISORY_PATTERN_TYPES - {"rf_manual_review"}


def normalize(name: str) -> str:
    """Keyword names as Robot Framework compares them."""
    return name.lower().replace(" ", "").replace("_", "")


def load_keywords(library: str) -> dict[str, dict[str, Any]]:
    data = json.loads((DATA / f"{library}.json").read_text(encoding="utf-8"))
    return {normalize(k["name"]): k for k in data["keywords"]}


SELENIUM = load_keywords("seleniumlibrary")
BROWSER = load_keywords("browser")
BUILTIN = {normalize(n) for n in dir(BuiltIn) if not n.startswith("_")}


class Converted(NamedTuple):
    code: str
    open_items: list[str]


class Call(NamedTuple):
    name: str
    args: list[str]


def convert(code: str) -> Converted:
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(code)
    items = [
        f"unsupported_keyword: {u.original_line}"
        for u in transformer.get_unsupported_keywords()
    ]
    items += [
        f"{p.pattern_type}: {p.code_snippet}"
        for p in transformer.get_unconverted_patterns()
        if p.pattern_type not in NOT_OPEN
    ]
    return Converted(out, items)


def convert_body(body: str) -> Converted:
    return convert(
        f"*** Settings ***\nLibrary    SeleniumLibrary\n\n*** Test Cases ***\nT\n{body}\n"
    )


def calls(code: str) -> list[Call]:
    """Every keyword call in the code, as Robot Framework parses it."""
    found: list[Call] = []

    class Collector(ModelVisitor):
        def visit_KeywordCall(self, node: Any) -> None:  # noqa: N802
            found.append(Call(str(node.keyword or ""), [str(a) for a in node.args]))

    Collector().visit(get_model(code))
    return found


def binding_problem(call: Call) -> str | None:
    """Why Browser (or BuiltIn) would not take this call as written, if so."""
    key = normalize(call.name)
    if key in BUILTIN and key not in BROWSER:
        return None
    keyword = BROWSER.get(key)
    if keyword is None:
        return f"'{call.name}' is not a Browser or BuiltIn keyword"
    args = keyword["args"]
    names = {a["name"] for a in args}
    selenium_names = {a["name"] for k in SELENIUM.values() for a in k["args"]}
    positional = 0
    for value in call.args:
        name = value.split("=", 1)[0] if "=" in value else None
        if name in names:
            continue
        # RF passes an unknown name=value on as plain text
        if name in selenium_names and name not in (
            "id",
            "name",
            "css",
            "xpath",
            "text",
        ):
            return f"'{value}' is passed to '{call.name}' as plain text"
        positional += 1
    has_varargs = any(a["kind"] == "VAR_POSITIONAL" for a in args)
    limit = sum(a["kind"] in ("POSITIONAL_OR_NAMED", "POSITIONAL_ONLY") for a in args)
    if positional > limit and not has_varargs:
        return f"'{call.name}' takes {limit} arguments, got {positional}"
    required = sum(a["required"] and a["kind"] == "POSITIONAL_OR_NAMED" for a in args)
    if len(call.args) < required:
        return f"'{call.name}' needs {required} arguments, got {len(call.args)}"
    return None


def known(case_id: str, failures: dict[str, str]) -> Any:
    """A parametrize entry; a known failure is strict, so fixing it must remove it."""
    reason = failures.get(case_id)
    marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
    return pytest.param(case_id, id=case_id, marks=marks)
