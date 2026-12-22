"""User keywords visible to a file, so a call that RF resolves to one is never
converted as the SeleniumLibrary keyword of the same name.

Robot Framework looks for a bare keyword name in the file's own keywords and
its imported resource files *before* any library. A suite that wraps
``Input Password`` in its own keyword of that name calls its own keyword; only
an explicit ``SeleniumLibrary.Input Password`` means the library. Converting
the bare call as the library keyword drops the suite's keyword from the flow
(found on the WebDemo suite: the converted login never entered a password).

Names are matched as RF does: case, spaces and underscores ignored, and
embedded arguments (``Close ${what}``) through RF's own matcher.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from robot.api import get_model
from robot.api.parsing import ModelVisitor
from robot.running.arguments.embedded import EmbeddedArguments

from .dependency_analyzer import DependencyAnalyzer

#: An explicit library prefix: the call means the library, whatever the suite defines
_LIBRARY_PREFIX = re.compile(r"^\s*(SeleniumLibrary|Selenium)\s*\.", re.IGNORECASE)


def _norm(name: str) -> str:
    return re.sub(r"[\s_]", "", name).lower()


class _KeywordNames(ModelVisitor):
    def __init__(self) -> None:
        self.names: list[str] = []

    def visit_Keyword(self, node: Any) -> None:  # noqa: N802 (RF visitor API)
        if node.name:
            self.names.append(str(node.name))


def _names_in(model: Any) -> list[str]:
    visitor = _KeywordNames()
    visitor.visit(model)
    return visitor.names


@dataclass
class UserKeywords:
    """Names of the user keywords a file can call without a prefix."""

    plain: set[str] = field(default_factory=set)
    embedded: list[Any] = field(default_factory=list)

    def add(self, name: str) -> None:
        pattern = EmbeddedArguments.from_name(name)
        if pattern is not None:
            self.embedded.append(pattern)
        else:
            self.plain.add(_norm(name))

    def shadows(self, call: str) -> bool:
        """Whether RF resolves this call to a user keyword, not a library keyword."""
        if not call or _LIBRARY_PREFIX.match(call):
            return False
        if _norm(call) in self.plain:
            return True
        return any(embedded_matches(e, call.strip()) for e in self.embedded)


def embedded_matches(embedded: Any, name: str) -> bool:
    """Whether a call name matches a keyword with embedded arguments, on every
    supported Robot Framework: ``EmbeddedArguments.matches()`` is new in RF 7.3;
    before it, ``match()`` returns a match object or None."""
    if hasattr(embedded, "matches"):
        return bool(embedded.matches(name))
    return embedded.match(name) is not None


def collect_user_keywords_for_source(
    model: Any, source_path: Path | None = None
) -> UserKeywords:
    """User keywords of the model being converted, plus every resource its file
    imports (transitively) when its location is known."""
    found = UserKeywords()
    for name in _names_in(model):
        found.add(name)
    if source_path is None:
        return found
    try:
        graph = DependencyAnalyzer.analyze(source_path)
    except Exception:  # noqa: BLE001 (best effort, like variable collection)
        return found
    for resource in graph.resources:
        if resource.suffix.lower() not in (".robot", ".resource"):
            continue
        try:
            for name in _names_in(get_model(str(resource))):
                found.add(name)
        except Exception:  # noqa: BLE001
            continue
    return found
