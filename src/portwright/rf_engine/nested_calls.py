"""Where BuiltIn's ``Run Keyword …`` family holds the keywords it runs.

The calls are found by position, as BuiltIn itself does, so an argument that
happens to read like a keyword name is never taken for a call.
"""

from collections.abc import Callable

from .keyword_names import normalize_keyword

#: Arguments before the nested keyword name.
_LEADING_ARGUMENTS = {
    normalize_keyword(name): count
    for name, count in {
        "Run Keyword": 0,
        "Run Keyword And Continue On Failure": 0,
        "Run Keyword And Ignore Error": 0,
        "Run Keyword And Return": 0,
        "Run Keyword And Return Status": 0,
        "Run Keyword And Warn On Failure": 0,
        "Run Keyword If All Tests Passed": 0,
        "Run Keyword If Any Tests Failed": 0,
        "Run Keyword If Test Failed": 0,
        "Run Keyword If Test Passed": 0,
        "Run Keyword If Timeout Occurred": 0,
        "Run Keyword And Expect Error": 1,
        "Run Keyword And Return If": 1,
        "Run Keyword If": 1,
        "Run Keyword Unless": 1,
        "Repeat Keyword": 1,
        "Wait Until Keyword Succeeds": 2,
    }.items()
}
_RUN_KEYWORDS = normalize_keyword("Run Keywords")
_RUN_KEYWORD_IF = normalize_keyword("Run Keyword If")

#: Converts one call; the result replaces it.
ConvertCall = Callable[[str, list[str]], list[str]]


def _bare(name: str) -> str:
    prefix, dot, rest = name.strip().rpartition(".")
    if dot and normalize_keyword(prefix) == "builtin":
        return normalize_keyword(rest)
    return normalize_keyword(name.strip())


def runs_keywords(name: str) -> bool:
    """Is this a BuiltIn keyword that takes another call as its arguments?"""
    bare = _bare(name)
    return bare == _RUN_KEYWORDS or bare in _LEADING_ARGUMENTS


def convert_nested_calls(name: str, args: list[str], convert: ConvertCall) -> list[str]:
    """The arguments of ``name`` with every call in them converted."""
    bare = _bare(name)
    if bare == _RUN_KEYWORDS:
        return _convert_run_keywords(args, convert)
    leading = _LEADING_ARGUMENTS[bare]
    if bare == _RUN_KEYWORD_IF:
        return _convert_branches(args, convert)
    if len(args) <= leading:
        return list(args)
    return [*args[:leading], *convert(args[leading], args[leading + 1 :])]


def _convert_run_keywords(args: list[str], convert: ConvertCall) -> list[str]:
    if "AND" in args:
        groups: list[list[str]] = [[]]
        for arg in args:
            if arg == "AND":
                groups.append([])
            else:
                groups[-1].append(arg)
    else:
        # without AND every argument is a keyword of its own
        groups = [[arg] for arg in args]
    converted = [convert(g[0], g[1:]) if g else [] for g in groups]
    if "AND" not in args and all(len(call) == 1 for call in converted):
        return [call[0] for call in converted]
    result: list[str] = []
    for index, call in enumerate(converted):
        result += (["AND"] if index else []) + call
    return result


def _convert_branches(args: list[str], convert: ConvertCall) -> list[str]:
    """``condition  keyword  args  [ELSE IF  condition  keyword …]  [ELSE  keyword …]``"""
    result: list[str] = []
    rest = list(args)
    while rest:
        end = next((i for i, a in enumerate(rest) if a in ("ELSE IF", "ELSE")), None)
        branch, rest = (rest, []) if end is None else (rest[:end], rest[end:])
        has_condition = not result or result[-1] == "ELSE IF"
        result += branch[:1] if has_condition else []
        call = branch[1:] if has_condition else branch
        if call:
            result += convert(call[0], call[1:])
        if rest:
            result.append(rest.pop(0))
    return result
