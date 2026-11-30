"""
Robot Framework AST transformer for SeleniumLibrary → Browser library conversion.

This module implements the main transformer that walks the Robot Framework AST
and converts SeleniumLibrary keywords to Browser library equivalents.
"""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from robot.api import get_model
from robot.api.parsing import (
    ElseHeader,
    ElseIfHeader,
    End,
    If,
    IfHeader,
    InlineIfHeader,
    ModelTransformer,
    Token,
)
from robot.parsing.model.statements import (
    Comment,
    KeywordCall,
    LibraryImport,
    Setup,
    SuiteSetup,
    SuiteTeardown,
    Teardown,
    TestSetup,
    TestTeardown,
)

from ..reporting.models import UnconvertedPattern
from .advisory_detector import RFAdvisoryDetector
from .arguments import SIGNATURES, CannotConvert, bind, select
from .frame_scope import analyze_frame_scopes, get_frame_chain
from .keyword_mappings import KEYWORD_MAPPINGS, normalize_timeout
from .keyword_names import KeywordNames, normalize_keyword
from .locator_converter import (
    BROWSER_NAME_MAPPINGS,
    LocatorNotConverted,
    convert_browser_name,
    convert_selenium_locator,
    explicit_strategy,
    is_none_locator,
)
from .locator_flow import (
    WHOLE_VARIABLE,
    LocatorUses,
    analyze,
    defined_values,
    is_library_keyword,
    variable_key,
)
from .nested_calls import convert_nested_calls, runs_keywords
from .residue_detector import RFResidueDetector, mark_processed
from .unsupported import (
    UnsupportedKeyword,
    create_commented_keyword,
    get_unsupported_reason,
    is_unsupported,
)
from .user_keywords import collect_user_keywords_for_source
from .variable_resolver import (
    collect_variables,
    collect_variables_for_source,
    resolve_variable_value,
)


def _selenium_alias(model: Any) -> str | None:
    """The name SeleniumLibrary is imported ``AS``, if any."""
    for section in model.sections:
        for item in section.body:
            if isinstance(item, LibraryImport) and "SeleniumLibrary" in str(item.name):
                if item.alias:
                    return str(item.alias)
    return None


#: SeleniumLibrary searches every frame for these; Browser library only the page.
_FRAME_TEXT_CHECKS = ("Page Should Contain", "Page Should Not Contain")


def _clicks_first(keyword: str, converted: str | None) -> bool:
    """``Press Keys`` on an element: several calls (Click, then a key at a time)."""
    return keyword == "Press Keys" and converted == "Press Keys"


def _is_open_step(comment: Comment) -> bool:
    """Part of the TODO that stands in for an unsupported step."""
    text = "".join(t.value for t in comment.tokens).strip()
    return text.startswith(
        ("# TODO: Manual conversion", "#   Original:", "#   Reason:")
    )


class RobotFrameworkTransformer(ModelTransformer):
    """
    Transform Robot Framework files from SeleniumLibrary to Browser library.

    This transformer:
    1. Converts SeleniumLibrary imports to Browser imports
    2. Transforms SeleniumLibrary keywords to Browser keywords
    3. Converts locator formats
    4. Handles complex transformations (e.g., Open Browser → New Browser + New Page)
    5. Comments out unsupported keywords with explanations

    Example:
        >>> transformer = RobotFrameworkTransformer()
        >>> result = transformer.convert_file(Path("test.robot"))
        >>> print(result)
        *** Settings ***
        Library    Browser
        ...
    """

    def __init__(
        self,
        default_prefix: str | None = None,
        project_uses: LocatorUses | None = None,
    ) -> None:
        """Initialize the transformer with conversion statistics.

        Args:
            default_prefix: Strategy for unprefixed locators (default: match as
                SeleniumLibrary does, by id or name)
            project_uses: How values are used across the project
                (:func:`.locator_flow.analyze` over every file). Without it,
                only the converted file's own uses count.
        """
        super().__init__()
        self.default_prefix = default_prefix
        self._project_uses = project_uses
        self._uses = project_uses or LocatorUses()
        self._keyword: str | None = None
        self._uses_frames = False
        self.conversion_stats = {
            "library_imports_converted": 0,
            "keywords_converted": 0,
            "locators_converted": 0,
            "browser_management_split": 0,
            "unsupported_keywords": 0,
            "frames_pierced": 0,
            "waits_before_action": 0,
        }
        self.unsupported_keywords: list[UnsupportedKeyword] = []
        self._names = KeywordNames()
        self._unconverted_patterns: list[UnconvertedPattern] = []
        # Statically-known variable values, used to infer a locator's strategy
        # from what the variable holds rather than how its reference is spelled.
        self._variables: dict[str, str] = {}
        # Frame chain enclosing the keyword call currently being converted.
        self._current_frame_chain: tuple[str, ...] = ()

    def _reset_state(self) -> None:
        """Reset per-file conversion state so the transformer is safely reusable."""
        for key in self.conversion_stats:
            self.conversion_stats[key] = 0
        self.unsupported_keywords.clear()
        self._unconverted_patterns.clear()
        self._variables = {}
        self._current_frame_chain = ()
        self._names = KeywordNames()

    def _convert_locator(self, locator: str, tags: tuple[str, ...] = ()) -> str:
        converted = (
            locator
            if WHOLE_VARIABLE.match(locator.strip()) and self._uses.rewritten(locator)
            else None
        )
        return self._pierce_frames(locator, tags, converted)

    def _pierce_frames(
        self, locator: str, tags: tuple[str, ...], converted: str | None
    ) -> str:
        """Convert a locator using this file's configured default prefix and
        its known variable values, piercing any enclosing iframes.

        Browser library selectors do not cross an iframe boundary on their own,
        so a locator written under an active ``Select Frame`` must name the
        frame chain explicitly via ``>>>``.
        """
        if converted is None:
            converted = convert_selenium_locator(
                locator,
                default_prefix=self.default_prefix,
                variables=self._variables,
                tags=tags,
            )
        if not self._current_frame_chain:
            return converted

        # Each frame locator is itself resolved inside the frames outside it,
        # so the chain composes left-to-right, outermost first.
        frames = [
            convert_selenium_locator(
                frame,
                default_prefix=self.default_prefix,
                variables=self._variables,
            )
            for frame in self._current_frame_chain
        ]
        return " >>> ".join([*frames, converted])

    def _handle_frame_keyword(
        self, node: KeywordCall, keyword: str, indent: str
    ) -> list[Comment]:
        """Consume Select/Unselect Frame, leaving a marker comment.

        The frame itself is not lost — FrameScopeAnalyzer has already recorded
        it against every keyword call inside the scope, and _convert_locator
        folds it into those locators as a ``>>>`` prefix.
        """
        if keyword == "Unselect Frame":
            return [
                Comment.from_params(
                    comment="# portwright: end of iframe scope (locators above were pierced with >>>)",
                    indent=indent,
                )
            ]

        args = [str(arg) for arg in node.args]
        if not args:
            return []

        # A nested frame's own locator lives inside the frames already open, so
        # convert it through the piercing path to report the full chain.
        frame_selector = self._convert_locator(args[0])
        self.conversion_stats["frames_pierced"] += 1
        # Report it too, so every "# TODO: [portwright]" in the output has a
        # matching entry in stdout/the report — the scope boundary is inferred
        # (it ends at Unselect Frame or the end of the keyword body), so a
        # reviewer should confirm it matches the original intent.
        self._unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="rf_iframe_scope",
                code_snippet="    ".join([keyword, *args]),
                suggested_fix=(
                    f"Locators in this scope were rewritten to pierce "
                    f"'{frame_selector}' with '>>>'. Confirm the scope ends "
                    "where the original Select/Unselect Frame pair intended."
                ),
            )
        )
        return [
            Comment.from_params(
                comment=(
                    f"# TODO: [portwright] iframe scope opened on '{frame_selector}' — "
                    "following locators were rewritten to pierce it with '>>>'. "
                    "Verify the scope ends where you expect."
                ),
                indent=indent,
            )
        ]

    def _run_advisory_detector(self, model: Any) -> Any:
        """Flag converted code whose Playwright behaviour differs from
        Selenium's (strict-mode risk, redundant waits, AJAX races, ...).
        Annotation only — never rewrites a keyword."""
        advisory_detector = RFAdvisoryDetector()
        model = advisory_detector.visit(model)
        self._unconverted_patterns.extend(advisory_detector.unconverted_patterns)
        self.conversion_stats["waits_before_action"] = (
            advisory_detector.waits_before_action
        )
        return model

    def _run_residue_detector(self, model: Any) -> Any:
        """Final catch-all pass: flag SeleniumLibrary references that
        survived the main conversion pass untouched (meta-keyword
        arguments, test/keyword-level fixtures, case/alias mismatches)
        instead of letting them pass through silently."""
        residue_detector = RFResidueDetector(self._names)
        model = residue_detector.visit(model)
        self._unconverted_patterns.extend(residue_detector.unconverted_patterns)
        return model

    def convert_file(self, file_path: Path) -> str:
        """
        Parse and convert a .robot or .resource file.

        Args:
            file_path: Path to the Robot Framework file

        Returns:
            Converted file content as string
        """
        self._reset_state()

        # Parse file to AST (don't use data_only to preserve formatting)
        model = get_model(str(file_path))

        # Locator strategy inference needs variable values from this file *and*
        # the resources it imports, so collect them before transforming.
        self._variables = collect_variables(file_path)
        self._uses = self._project_uses or analyze([model])
        self._uses_frames = self._uses.selects_frames or (
            "selectframe"
            in file_path.read_text(encoding="utf-8")
            .lower()
            .replace(" ", "")
            .replace("_", "")
        )
        # A bare call RF resolves to the suite's own keyword is not a library call
        self._names = KeywordNames(
            collect_user_keywords_for_source(model, source_path=file_path),
            library_alias=_selenium_alias(model),
        )

        # Frame context is sequential, so it must be resolved in document order
        # before the main (bottom-up) conversion pass runs.
        analyze_frame_scopes(model, self._names)

        # Transform the model
        transformed_model = self.visit(model)
        transformed_model = self._run_advisory_detector(transformed_model)
        transformed_model = self._run_residue_detector(transformed_model)

        # Return as text using save()
        import io

        output = io.StringIO()
        transformed_model.save(output)
        return output.getvalue()

    def convert_code(self, code: str, source_path: Path | None = None) -> str:
        """
        Parse and convert Robot Framework code string.

        Args:
            code: Robot Framework file content
            source_path: Where this content came from, if known. Only used to
                resolve variables defined in imported resource files — the
                conversion itself always operates on ``code``, not on disk.

        Returns:
            Converted file content
        """
        self._reset_state()

        # Parse string to model (don't use data_only to preserve formatting)
        model = get_model(code)

        # Variables from imported resources need the file's location; without
        # one, only this snippet's own variables are resolvable.
        self._variables = collect_variables_for_source(model, source_path=source_path)
        self._uses = self._project_uses or analyze([model])
        self._uses_frames = self._uses.selects_frames or (
            "selectframe" in code.lower().replace(" ", "").replace("_", "")
        )
        self._names = KeywordNames(
            collect_user_keywords_for_source(model, source_path=source_path),
            library_alias=_selenium_alias(model),
        )

        # Frame context is sequential, so it must be resolved in document order
        # before the main (bottom-up) conversion pass runs.
        analyze_frame_scopes(model, self._names)

        # Transform
        transformed = self.visit(model)
        transformed = self._run_advisory_detector(transformed)
        transformed = self._run_residue_detector(transformed)

        # Return as string using save()
        import io

        output = io.StringIO()
        transformed.save(output)
        return output.getvalue()

    def get_unconverted_patterns(self) -> list[UnconvertedPattern]:
        """Return SeleniumLibrary residue flagged by the final catch-all pass."""
        return list(self._unconverted_patterns)

    def get_conversion_stats(self) -> dict[str, int]:
        """Return conversion statistics."""
        return self.conversion_stats.copy()

    def get_unsupported_keywords(self) -> list[UnsupportedKeyword]:
        """Return list of unsupported keywords encountered."""
        return self.unsupported_keywords.copy()

    @staticmethod
    def _get_indent(node: Any) -> str:
        """Extract the leading SEPARATOR token value from a node's tokens.

        Args:
            node: Any AST node with a ``tokens`` attribute.

        Returns:
            The whitespace string before the first non-separator token,
            or ``\"    \"`` (four spaces) when no separator is present.
        """
        if node.tokens and node.tokens[0].type == Token.SEPARATOR:
            return node.tokens[0].value
        return "    "

    @staticmethod
    def _set_indent(node: Any, indent: str) -> None:
        """Replace the leading SEPARATOR token on a node's tokens.

        If the node already starts with a SEPARATOR token its value is
        overwritten; otherwise a new SEPARATOR token is prepended.

        Args:
            node: AST node whose ``tokens`` attribute will be mutated.
            indent: Whitespace string to set as the new indentation.
        """
        if node.tokens and node.tokens[0].type == Token.SEPARATOR:
            node.tokens = (Token(Token.SEPARATOR, indent),) + node.tokens[1:]
        else:
            node.tokens = (Token(Token.SEPARATOR, indent),) + tuple(node.tokens)

    def visit_LibraryImport(self, node: LibraryImport) -> Any:  # noqa: N802
        """
        Convert SeleniumLibrary import to Browser library import.

        Args:
            node: LibraryImport AST node

        Returns:
            Modified LibraryImport node
        """
        if not (node.name and "SeleniumLibrary" in str(node.name)):
            return node
        # Modify the NAME token directly (properties are read-only)
        for token in node.tokens:
            if token.type == Token.NAME and "SeleniumLibrary" in token.value:
                token.value = "Browser"
                break
        self.conversion_stats["library_imports_converted"] += 1
        if not node.args:
            return node

        args = [str(arg) for arg in node.args]
        try:
            replaced = self._import_options(args)
            reason: CannotConvert | None = None
        except CannotConvert as error:
            replaced = [None] * len(args)
            reason = error
        arguments = iter(replaced)
        kept: list[Any] = []
        for token in node.tokens:
            if token.type == Token.ARGUMENT:
                new = next(arguments)
                if new is None:
                    if kept and kept[-1].type == Token.SEPARATOR:
                        kept.pop()
                    continue
                token.value = new
            kept.append(token)
        node.tokens = tuple(kept)
        if reason is None:
            return node
        snippet = "    ".join(["Library    SeleniumLibrary", *args])
        self._record_open_argument(node, snippet, reason)
        comment = Comment.from_params(
            comment=f"# TODO: Manual conversion required - {reason}: {snippet}",
            indent="",
        )
        return [comment, node]

    @staticmethod
    def _import_options(args: list[str]) -> list[str | None]:
        """Browser library import options for SeleniumLibrary's, cell by cell
        (``None``: dropped). Only ``timeout`` (SeleniumLibrary's default wait,
        a wait for every Browser library keyword) and a disabled
        ``run_on_failure`` carry over; any other option not at its default is open.
        """
        bound = bind("SeleniumLibrary", args)
        out: list[str | None] = []
        for position, cell in enumerate(args):
            name = bound.name_of(cell, position)
            value = bound.given(name)
            if name == "timeout":  # also at its default: Browser library's is 10 s
                out.append(f"timeout={normalize_timeout(bound.values[name])}")
            elif value is None:
                out.append(None)
            elif name == "run_on_failure" and value.strip().lower() in (
                "nothing",
                "none",
                "${none}",
            ):
                out.append("run_on_failure=${None}")
            else:
                raise CannotConvert(f"import option '{name}={value}' is not converted")
        return out

    def visit_SuiteSetup(self, node: SuiteSetup) -> Any:
        """Convert keyword in Suite Setup setting."""
        return self._convert_fixture_keyword(node, SuiteSetup)

    def visit_SuiteTeardown(self, node: SuiteTeardown) -> Any:
        """Convert keyword in Suite Teardown setting."""
        return self._convert_fixture_keyword(node, SuiteTeardown)

    def visit_TestSetup(self, node: TestSetup) -> Any:
        """Convert keyword in Test Setup setting."""
        return self._convert_fixture_keyword(node, TestSetup)

    def visit_TestTeardown(self, node: TestTeardown) -> Any:
        """Convert keyword in Test Teardown setting."""
        return self._convert_fixture_keyword(node, TestTeardown)

    def visit_Setup(self, node: Setup) -> Any:
        """Convert keyword in a test/keyword-level [Setup]."""
        return self._convert_fixture_keyword(node, Setup)

    def visit_Teardown(self, node: Teardown) -> Any:
        """Convert keyword in a test/keyword-level [Teardown]."""
        return self._convert_fixture_keyword(node, Teardown)

    def _convert_fixture_keyword(self, node: Any, node_class: Any) -> Any:
        """
        Convert the keyword called by a Setup/Teardown-shaped fixture
        (test/keyword-level [Setup]/[Teardown], or the settings-table Suite
        Setup/Suite Teardown/Test Setup/Test Teardown).

        Reuses the same lookup, locator-conversion and argument-transform
        logic as ordinary body keywords (`_convert_keyword`) — the only
        difference is which node type gets constructed at the end, since
        fixtures have no `assign` field and (for the settings-table
        variants) no leading indent.

        Deliberately left untouched, to keep flagging via the residue
        detector instead of guessing:
        - Unsupported keywords — replacing the statement here (rather than
          commenting out a step in a body) could silently drop cleanup
          behavior (e.g. a browser that never closes) instead of just
          skipping one step.
        - "Open Browser" — expands to two keywords in the main body, but a
          fixture can only hold one statement.

        Args:
            node: The Setup/Teardown/SuiteSetup/SuiteTeardown/TestSetup/
                TestTeardown AST node.
            node_class: The concrete class to reconstruct the node as.

        Returns:
            The original node, a converted replacement, or
            [manual-review comment, converted replacement].
        """
        if not node.name:
            return node

        keyword = str(node.name).strip()
        args = [str(arg) for arg in node.args] if node.args else []
        self._current_frame_chain = ()
        canonical = self._names.resolve(keyword)
        mapping: Mapping[str, Any] = {}
        flag: list[Comment] = []

        if canonical is not None:
            mapping = KEYWORD_MAPPINGS.get(canonical, {})
            if not mapping or mapping.get("requires_expansion"):
                return node
            try:
                new_keyword_name, args = self._apply_mapping(canonical, args)
                if _clicks_first(canonical, new_keyword_name):
                    return node
            except CannotConvert as error:
                snippet = "    ".join([keyword, *args])
                self._record_open_argument(node, snippet, error)
                comment = Comment.from_params(
                    comment=f"# TODO: Manual conversion required - {error}: {snippet}",
                    indent=self._get_indent(node),
                )
                return [comment, mark_processed(node)]
        elif runs_keywords(keyword):
            new_keyword_name = keyword
            args, complete = self._convert_nested(keyword, args)
            if not complete:
                flag = [self._flag_residue(node, keyword)]
        else:
            return node

        kwargs: dict[str, Any] = {"name": new_keyword_name, "args": args}
        if (
            hasattr(node, "tokens")
            and node.tokens
            and node.tokens[0].type == Token.SEPARATOR
        ):
            kwargs["indent"] = node.tokens[0].value

        new_node = mark_processed(node_class.from_params(**kwargs))
        if flag:
            return [*flag, new_node]

        if mapping.get("requires_manual_review", False):
            self._record_manual_review(node, keyword, mapping)
            indent = kwargs.get("indent", "")
            todo_comment = Comment.from_params(
                comment=f"# TODO: Manually verify this converted keyword - {keyword} conversion may need adjustment",
                indent=indent,
            )
            return [todo_comment, new_node]

        return new_node

    # ── locators defined away from the call (locator_flow.py) ──────────────

    def _locator_value(
        self, value: str, use: str | None
    ) -> tuple[str, CannotConvert | None]:
        """A value that may reach a locator: rewritten when ``use`` is None (it
        is used only as a locator), else left as it is and open if it looks
        like a SeleniumLibrary locator (``use`` says why)."""
        if not explicit_strategy(value) or use == "":
            return value, None
        if use is not None:
            return value, LocatorNotConverted(
                f"'{value}' looks like a SeleniumLibrary locator, {use}"
            )
        try:
            return convert_selenium_locator(value, variables=self._variables), None
        except LocatorNotConverted as error:
            return value, error

    def _rewrite_cells(self, node: Any, rewrite: Any, indent: str) -> Any:
        """Apply ``rewrite(position, cell) -> (cell, error)`` to the node's
        argument cells; an error leaves a TODO above the node."""
        errors: list[CannotConvert] = []
        position = 0
        for token in node.tokens:
            if token.type != Token.ARGUMENT:
                continue
            token.value, error = rewrite(position, token.value)
            position += 1
            if error is not None:
                errors.append(error)
        if not errors:
            return node
        snippet = "    ".join(
            t.value for t in node.tokens if t.type not in (Token.SEPARATOR, Token.EOL)
        ).strip()
        reason = LocatorNotConverted("; ".join(str(e) for e in errors))
        self._record_open_argument(node, snippet, reason)
        comment = Comment.from_params(
            comment=f"# TODO: Manual conversion required - locator not converted: {reason}",
            indent=indent,
        )
        return [comment, node]

    def _definition_use(self, names: list[str]) -> str | None:
        """None when every one of these variables is used only as a locator;
        "" when the whole project was read and none is used at all (nothing
        reads the value, so it stays as written without a TODO)."""
        if self._uses.whole_project and all(
            not self._uses.variables.get(variable_key(n)) for n in names
        ):
            return ""
        for name in names:
            if not self._uses.variable_is_locator(name):
                return self._uses.use_of(name)
        return None

    def visit_Variable(self, node: Any) -> Any:  # noqa: N802
        use = self._definition_use([str(node.name)])
        is_dict = str(node.name).startswith("&")

        def rewrite(_: int, cell: str) -> tuple[str, CannotConvert | None]:
            if is_dict and "=" in cell:
                key, _sep, value = cell.partition("=")
                new, error = self._locator_value(value, use)
                return f"{key}={new}", error
            return self._locator_value(cell, use)

        return self._rewrite_cells(node, rewrite, "")

    def visit_Var(self, node: Any) -> Any:  # noqa: N802
        use = self._definition_use([str(node.name)])
        return self._rewrite_cells(
            node, lambda _, cell: self._locator_value(cell, use), self._get_indent(node)
        )

    def _rewrite_definition(self, node: Any, targets: list[str], skip: int) -> Any:
        """``Set Variable``, ``Set Test Variable``, ``Create List`` and the like."""
        use = self._definition_use(targets)
        is_dict = "dictionary" in str(node.keyword).lower()

        def rewrite(position: int, cell: str) -> tuple[str, CannotConvert | None]:
            if position < skip:
                return cell, None
            if is_dict and "=" in cell:
                key, _sep, value = cell.partition("=")
                new, error = self._locator_value(value, use)
                return f"{key}={new}", error
            return self._locator_value(cell, use)

        return self._rewrite_cells(
            mark_processed(node), rewrite, self._get_indent(node)
        )

    def visit_Keyword(self, node: Any) -> Any:  # noqa: N802
        self._keyword = str(node.name)
        try:
            return self.generic_visit(node)
        finally:
            self._keyword = None

    def visit_Arguments(self, node: Any) -> Any:  # noqa: N802
        positions = self._uses.locator_positions(self._keyword or "")
        scope = "the project" if self._uses.whole_project else "this file"

        def rewrite(position: int, cell: str) -> tuple[str, CannotConvert | None]:
            variable, separator, default = cell.partition("=")
            if not separator:
                return cell, None
            use = (
                None
                if position in positions
                else f"not used only as a locator in {scope}"
            )
            new, error = self._locator_value(default, use)
            return f"{variable}={new}", error

        return self._rewrite_cells(node, rewrite, self._get_indent(node))

    def visit_ReturnStatement(self, node: Any) -> Any:  # noqa: N802
        return self._rewrite_cells(
            node,
            lambda _, cell: self._locator_value(cell, "returned"),
            self._get_indent(node),
        )

    def _rewrite_passed_locators(self, node: Any, keyword: str, indent: str) -> Any:
        """Literal values passed to the suite's own keyword: rewritten where it
        uses the argument only as a locator; open if they look like a locator
        and it does not, or if the keyword is unknown here."""
        if is_library_keyword(keyword):
            return mark_processed(node)
        scope = "the project" if self._uses.whole_project else "this file"
        if not self._uses.is_user_keyword(keyword):
            use = f"passed to '{keyword}', which is not defined in {scope}"
            return self._rewrite_cells(
                mark_processed(node),
                lambda _, cell: self._locator_value(cell, use),
                indent,
            )
        positions = self._uses.locator_positions(keyword)
        names = self._uses.keywords[normalize_keyword(keyword)]

        def rewrite(position: int, cell: str) -> tuple[str, CannotConvert | None]:
            named, separator, value = cell.partition("=")
            key = named.strip().lower().replace("_", "").replace(" ", "")
            prefix = ""
            if separator and key in names:
                position, prefix, cell = names.index(key), f"{named}=", value
            if position not in positions:
                use = f"passed to '{keyword}', which does not use it only as a locator"
                new, error = self._locator_value(cell, use)
                return prefix + new, error
            if "{" in cell or is_none_locator(cell):
                return prefix + cell, None
            try:
                new = convert_selenium_locator(
                    cell, default_prefix=self.default_prefix, variables=self._variables
                )
                return prefix + new, None
            except LocatorNotConverted as error:
                return prefix + cell, error

        return self._rewrite_cells(mark_processed(node), rewrite, indent)

    def visit_KeywordCall(self, node: KeywordCall) -> Any:  # noqa: N802
        """Convert one call. RF's visitor gets here from every kind of body:
        tests, keywords, IF, FOR, WHILE, TRY and GROUP, at any depth."""
        result = self._maybe_expand_keyword(node)
        return result if isinstance(result, list) else [result]

    def _visit_block(self, node: Any) -> Any:
        """Convert a block's body, and keep it a body.

        Frame switches leave only a comment, and RF rejects an empty block. A
        block emptied by an unsupported step stays empty: it must not start to
        pass.
        """
        node = self.generic_visit(node)
        if node.body and all(
            isinstance(item, Comment) and not _is_open_step(item) for item in node.body
        ):
            indent = self._get_indent(node.body[-1])
            node.body.append(KeywordCall.from_params("No Operation", indent=indent))
        return node

    def visit_For(self, node: Any) -> Any:  # noqa: N802
        return self._visit_block(node)

    def visit_While(self, node: Any) -> Any:  # noqa: N802
        return self._visit_block(node)

    def visit_Try(self, node: Any) -> Any:  # noqa: N802
        return self._visit_block(node)

    def visit_Group(self, node: Any) -> Any:  # noqa: N802
        return self._visit_block(node)

    def visit_If(self, node: If) -> If:  # noqa: N802
        """Convert the branches; an inline IF becomes a block.

        A converted call can need several lines (a TODO, two keywords), which an
        inline IF has no room for.
        """
        inline = isinstance(node.header, InlineIfHeader)
        node = self._visit_block(node)
        if inline:
            self._expand_inline_if(node)
        return node

    def _expand_inline_if(self, node: If) -> None:
        indent = self._get_indent(node.header)
        body_indent = indent + "    "
        assign = [str(a) for a in node.header.assign]

        branch: If | None = node
        while branch is not None:
            header = branch.header
            if isinstance(header, ElseHeader):
                branch.header = ElseHeader.from_params(indent=indent)
            elif isinstance(header, ElseIfHeader):
                branch.header = ElseIfHeader.from_params(
                    header.condition, indent=indent
                )
            else:
                branch.header = IfHeader.from_params(header.condition, indent=indent)
            for item in branch.body:
                self._set_indent(item, body_indent)
                self._end_line(item)
            if assign:
                self._assign_result(branch.body, assign)
            if assign and branch.orelse is None and not isinstance(header, ElseHeader):
                # what RF assigns when no branch of an inline IF runs
                branch.orelse = If(
                    ElseHeader.from_params(indent=indent),
                    body=[
                        KeywordCall.from_params(
                            "Set Variable",
                            args=["${None}"] * len(assign),
                            assign=assign,
                            indent=body_indent,
                        )
                    ],
                )
                break
            branch = branch.orelse
        node.end = End.from_params(indent=indent)

    @staticmethod
    def _end_line(node: Any) -> None:
        """An inline branch ends in a separator; a block's statement in a newline."""
        tokens = list(node.tokens)
        while tokens and tokens[-1].type in (Token.SEPARATOR, Token.EOL):
            tokens.pop()
        node.tokens = (*tokens, Token(Token.EOL, "\n"))

    @staticmethod
    def _assign_result(body: list[Any], assign: list[str]) -> None:
        """Give the branch's last call the variables of the inline IF."""
        for item in reversed(body):
            if isinstance(item, KeywordCall):
                tokens = list(item.tokens)
                targets: list[Token] = []
                for name in assign:
                    targets += [
                        Token(Token.ASSIGN, name),
                        Token(Token.SEPARATOR, "    "),
                    ]
                item.tokens = (tokens[0], *targets, *tokens[1:])
                return

    def _maybe_expand_keyword(
        self, node: KeywordCall
    ) -> KeywordCall | list[KeywordCall | Comment]:
        """
        Check if keyword needs expansion and convert it.

        Args:
            node: KeywordCall AST node

        Returns:
            Either the converted keyword or a list of keywords/comments (for expansions or manual review)
        """
        written = str(node.keyword).strip() if node.keyword else ""

        # Preserve the original indentation of this keyword call
        indent = self._get_indent(node)

        # Locators in this call must pierce whatever iframes enclose it.
        self._current_frame_chain = get_frame_chain(node)

        keyword = self._names.resolve(written)
        if keyword is None:
            # not SeleniumLibrary's, or the suite's own keyword of that name
            return self._convert_calls_in_arguments(node, written, indent)
        try:
            return self._convert_selenium_call(node, keyword, indent)
        except CannotConvert as error:
            return self._leave_open(node, keyword, error, indent)

    def _convert_selenium_call(
        self, node: KeywordCall, keyword: str, indent: str
    ) -> KeywordCall | list[KeywordCall | Comment]:
        """Convert a call of a known SeleniumLibrary keyword (may raise CannotConvert)."""
        # Special case: Open Browser expands to 2 keywords
        if keyword == "Open Browser":
            return self._expand_open_browser(node, indent)

        # Special case: List Selection Should Be expands to 2 keywords
        if keyword == "List Selection Should Be":
            return self._expand_list_selection_assertion(node, indent)

        # Frame switching has no Playwright equivalent as a *statement* — the
        # frame becomes part of each locator instead (see _convert_locator), so
        # these two keywords are consumed here and leave only a scope marker.
        if keyword in ("Select Frame", "Unselect Frame"):
            return self._handle_frame_keyword(node, keyword, indent)

        # Special case: Scroll Element Into View — add redundancy note
        if keyword == "Scroll Element Into View":
            converted = self._convert_keyword(node, keyword, indent)
            return [
                Comment.from_params(
                    comment="# NOTE: Scroll To Element may be redundant — Playwright auto-scrolls before Click/Fill/Type",
                    indent=indent,
                ),
                converted,
            ]

        # Check if unsupported
        if is_unsupported(keyword):
            return self._handle_unsupported_keyword(node, keyword, indent)

        # Check if requires manual review (before standard conversion)
        if keyword in KEYWORD_MAPPINGS:
            mapping = KEYWORD_MAPPINGS[keyword]
            if mapping.get("requires_manual_review", False):
                return self._add_manual_review_comment(node, keyword, indent)

        converted = self._convert_keyword(node, keyword, indent)
        if keyword in ("Get Selected List Label", "Get Selected List Value"):
            return self._first_selected(converted, indent)
        if keyword in _FRAME_TEXT_CHECKS and self._uses_frames:
            return [self._frame_text_note(node, keyword, indent), converted]
        if _clicks_first(keyword, converted.keyword):
            # SeleniumLibrary clicks the element, then sends the keys to whatever
            # has focus. Browser's Press Keys aims each key at the element again,
            # which a slider, for one, can take differently.
            selector, *keys = converted.args
            calls = [
                KeywordCall.from_params(name="Click", args=[selector], indent=indent)
            ]
            calls += [
                KeywordCall.from_params(
                    name="Keyboard Key", args=["press", key], indent=indent
                )
                for key in keys
            ]
            return [mark_processed(call) for call in calls]
        return converted

    def _convert_calls_in_arguments(
        self, node: KeywordCall, keyword: str, indent: str
    ) -> KeywordCall | list[KeywordCall | Comment]:
        """Convert the calls that ``Run Keyword …`` and the like hold as arguments.

        Other keywords may take a call too (a suite's own retry keyword). There
        only a name with an explicit library prefix is certain to be one.
        """
        args = [str(arg) for arg in node.args]
        variable, values = defined_values(keyword, args)
        if values:
            targets = [variable] if variable else [str(a) for a in node.assign]
            return self._rewrite_definition(node, targets, len(args) - len(values))
        if runs_keywords(keyword):
            new_args, complete = self._convert_nested(keyword, args)
        else:
            new_args, complete = self._convert_prefixed(args)
            if complete and new_args == args:
                return self._rewrite_passed_locators(node, keyword, indent)
        if new_args == args and complete:
            return mark_processed(node)

        new_node = mark_processed(
            KeywordCall.from_params(
                name=keyword,
                args=new_args,
                assign=list(node.assign) if node.assign else (),
                indent=indent,
            )
        )
        if complete:
            return new_node
        return [self._flag_residue(node, keyword), new_node]

    def _convert_nested(self, keyword: str, args: list[str]) -> tuple[list[str], bool]:
        """Arguments with their calls converted, and whether all of them could be.

        A call that cannot be written as one call (no equivalent, two keywords,
        needs checking) stays as it is.
        """
        complete = True

        def convert(name: str, call_args: list[str]) -> list[str]:
            nonlocal complete
            if self._names.resolve(name) is None:
                if runs_keywords(name):
                    return [name, *convert_nested_calls(name, call_args, convert)]
                new_args, done = self._convert_prefixed(call_args)
                complete = complete and done
                return [name, *new_args]
            converted = self._convert_single_call(name, call_args)
            if converted is None:
                complete = False
                return [name, *call_args]
            return converted

        return convert_nested_calls(keyword, args, convert), complete

    def _convert_prefixed(self, args: list[str]) -> tuple[list[str], bool]:
        """Convert a call whose name carries the library prefix, if there is one."""
        for index, arg in enumerate(args):
            explicit, _ = self._names.split_prefix(arg)
            if not explicit or self._names.resolve(arg) is None:
                continue
            converted = self._convert_single_call(arg, args[index + 1 :])
            if converted is None:
                return list(args), False
            return [*args[:index], *converted], True
        return list(args), True

    def _convert_single_call(self, name: str, args: list[str]) -> list[str] | None:
        """Keyword and arguments of the converted call; ``None`` if it needs more
        than one call, has no equivalent, or must be checked by hand."""
        canonical = self._names.resolve(name)
        mapping = KEYWORD_MAPPINGS.get(canonical or "")
        if canonical is None or mapping is None:
            return None
        if mapping.get("requires_manual_review") or mapping.get("requires_expansion"):
            return None
        try:
            new_name, new_args = self._apply_mapping(canonical, args)
        except CannotConvert:
            return None
        if _clicks_first(canonical, new_name):
            return None
        return [new_name, *new_args]

    def _apply_mapping(self, canonical: str, args: list[str]) -> tuple[str, list[str]]:
        """Convert one call with its mapping: arguments, locators, keyword name.

        Raises :class:`CannotConvert` when a given argument cannot be carried
        over: the call is then left open, never converted without it.
        """
        mapping = KEYWORD_MAPPINGS[canonical]
        bound = bind(canonical, list(args))
        required = tuple(p.name for p in SIGNATURES[canonical] if p.required)
        uses = mapping.get("uses", required)
        named = mapping.get("named", {})
        select(bound, uses, named)  # before anything is counted
        default_locators = ("locator",) if mapping.get("convert_locator") else ()
        converted = 0
        for name in mapping.get("locators", default_locators):
            if bound.given(name) is not None:
                tags = mapping.get("tags", ()) if name == "locator" else ()
                bound.values[name] = self._convert_locator(bound.values[name], tags)
                converted += 1
        args = select(bound, uses, named)

        new_keyword = mapping["new_keyword"]
        new_name = new_keyword(args) if callable(new_keyword) else new_keyword
        if "transform_args" in mapping:
            args = mapping["transform_args"](args)
        for name, browser_name in named.items():
            value = bound.given(name)
            if value is not None:
                if browser_name == "timeout":
                    value = normalize_timeout(value)
                args.append(f"{browser_name}={value}")
        self.conversion_stats["locators_converted"] += converted
        self.conversion_stats["keywords_converted"] += 1
        return new_name, args

    def _leave_open(
        self, node: Any, keyword: str, reason: CannotConvert, indent: str = "    "
    ) -> list[Comment]:
        """Comment out a call that cannot be converted as written, and report it."""
        written = str(getattr(node, "keyword", None) or keyword).strip()
        args = [str(a) for a in node.args]
        snippet = "    ".join([written, *args])
        self._record_open_argument(node, snippet, reason)
        what = "locator" if isinstance(reason, LocatorNotConverted) else "argument"
        lines = (
            f"# TODO: Manual conversion required - {what} not converted",
            f"#   Original: {snippet}",
            f"#   Reason: {reason}",
        )
        return [Comment.from_params(comment=line, indent=indent) for line in lines]

    @staticmethod
    def _first_selected(
        converted: KeywordCall, indent: str
    ) -> KeywordCall | list[KeywordCall | Comment]:
        """SeleniumLibrary returns the first selected option; Browser library
        returns them all, as a list."""
        if not converted.assign:
            return converted
        variable = str(converted.assign[0]).rstrip("= ")
        first = KeywordCall.from_params(
            name="Set Variable",
            args=[f"{variable}[0]"],
            assign=[str(converted.assign[0])],
            indent=indent,
        )
        return [converted, mark_processed(first)]

    def _frame_text_note(self, node: Any, keyword: str, indent: str) -> Comment:
        snippet = "    ".join([keyword, *(str(a) for a in node.args)])
        self._unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="rf_frame_text",
                code_snippet=snippet,
                suggested_fix=(
                    "SeleniumLibrary also searched the text in every frame; the "
                    "converted check looks at the page only. This file selects "
                    "frames: if the text is in one, check it inside the frame."
                ),
            )
        )
        return Comment.from_params(
            comment=(
                "# TODO: [portwright] SeleniumLibrary searched this text in frames "
                "too; the converted check only searches the page."
            ),
            indent=indent,
        )

    def _record_open_argument(
        self, node: Any, snippet: str, reason: CannotConvert
    ) -> None:
        lineno = getattr(node, "lineno", None)
        if isinstance(reason, LocatorNotConverted):
            pattern_type = "rf_unsupported_locator"
            why = (
                "The call was not converted, because no Browser library selector "
                "finds the same elements: convert it by hand."
            )
        else:
            pattern_type = "rf_unsupported_argument"
            why = (
                "The call was not converted, because leaving the argument out "
                "would change what the step does or checks: convert it by hand."
            )
        self._unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type=pattern_type,
                code_snippet=snippet,
                line_numbers=(
                    [lineno] if isinstance(lineno, int) and lineno > 0 else None
                ),
                suggested_fix=f"{reason}. {why}",
            )
        )

    def _flag_residue(self, node: Any, keyword: str) -> Comment:
        """Report a call that still holds SeleniumLibrary keywords."""
        comment, pattern = RFResidueDetector.finding(node, keyword)
        self._unconverted_patterns.append(pattern)
        return comment

    def _expand_open_browser(
        self, node: KeywordCall, indent: str = "    "
    ) -> list[KeywordCall]:
        """
        Expand 'Open Browser' into 'New Browser' + 'New Page'.

        SeleniumLibrary:
            Open Browser    https://example.com    chrome

        Browser library:
            New Browser    chromium    headless=false
            New Page       https://example.com

        Only the URL and the browser are carried over; SeleniumLibrary's default
        browser is Firefox. A browser in a variable is read from the suite's
        variables (a ``--variable`` on the command line is not seen). Anything
        else (alias, grid, options, a browser not known before the run) raises
        CannotConvert.
        """
        bound = bind("Open Browser", [str(arg) for arg in node.args])
        for name, value in bound.values.items():
            if name not in ("url", "browser") and bound.given(name) is not None:
                raise CannotConvert(f"'{name}={value}' is not converted")
        url = bound.given("url") or "about:blank"
        browser = bound.values.get("browser", "firefox")
        if "${" in browser:
            whole = re.fullmatch(r"\$\{[^{}]+\}", browser.strip())
            resolved = (
                resolve_variable_value(browser, self._variables) if whole else None
            )
            if resolved is None or "${" in resolved:
                raise CannotConvert(f"browser '{browser}' is not known before the run")
            browser = resolved
        name = browser.strip().lower().replace(" ", "")
        if name not in BROWSER_NAME_MAPPINGS:
            raise CannotConvert(f"browser '{browser}' cannot be converted")
        headless = "true" if name.startswith("headless") else "false"

        assign = list(node.assign) if node.assign else ()
        new_browser = KeywordCall.from_params(
            name="New Browser",
            args=[convert_browser_name(name), f"headless={headless}"],
            assign=assign,
            indent=indent,
        )
        new_page = KeywordCall.from_params(name="New Page", args=[url], indent=indent)

        self.conversion_stats["browser_management_split"] += 1
        return [mark_processed(new_browser), mark_processed(new_page)]

    def _expand_list_selection_assertion(
        self, node: KeywordCall, indent: str = "    "
    ) -> list[KeywordCall | Comment]:
        """
        Expand 'List Selection Should Be'.

        SeleniumLibrary passes when the selected options' labels, or their values,
        are exactly the expected ones, in any order:

            ${selected_labels}=    Get Selected Options    locator    label
            ${selected_values}=    Get Selected Options    locator    value
            ${expected_selection}=    Create List    L1    L2
            Should Be True    sorted($expected_selection) in (sorted($selected_labels), sorted($selected_values))

        The expected values are compared as variables, never written into the
        expression.
        """
        bound = bind("List Selection Should Be", [str(arg) for arg in node.args])
        select(bound, ("locator", "*expected"), {})
        locator = self._convert_locator(bound.values["locator"], ("list",))
        self.conversion_stats["locators_converted"] += 1

        calls = [
            KeywordCall.from_params(
                name="Get Selected Options",
                args=[locator, "label"],
                assign=["${selected_labels}"],
                indent=indent,
            ),
            KeywordCall.from_params(
                name="Get Selected Options",
                args=[locator, "value"],
                assign=["${selected_values}"],
                indent=indent,
            ),
            KeywordCall.from_params(
                name="Create List",
                args=bound.varargs,
                assign=["${expected_selection}"],
                indent=indent,
            ),
            KeywordCall.from_params(
                name="Should Be True",
                args=[
                    "sorted($expected_selection) in "
                    "(sorted($selected_labels), sorted($selected_values))"
                ],
                indent=indent,
            ),
        ]
        self.conversion_stats["keywords_converted"] += 1
        return [mark_processed(call) for call in calls]

    def _handle_unsupported_keyword(
        self, node: KeywordCall, keyword: str, indent: str = "    "
    ) -> list[Comment | KeywordCall]:
        """
        Handle unsupported keyword by commenting it out with explanation.

        Args:
            node: The KeywordCall node
            keyword: The keyword name
            indent: Whitespace indentation to preserve for the new nodes.

        Returns:
            List containing comment explaining why keyword is unsupported
        """
        args = [str(arg) for arg in node.args]
        reason = get_unsupported_reason(keyword)

        # Track for reporting
        unsupported = UnsupportedKeyword(
            keyword=keyword,
            reason=reason,
            original_line=f"{keyword}    {'    '.join(args)}",
        )
        self.unsupported_keywords.append(unsupported)
        self.conversion_stats["unsupported_keywords"] += 1

        # Create commented version
        commented_text = create_commented_keyword(keyword, args, reason)

        # Convert to Comment nodes
        # Note: Comment.from_params() needs the # prefix in the comment text
        comment_lines = commented_text.split("\n")
        comments = [
            Comment.from_params(comment=line, indent=indent) for line in comment_lines
        ]

        return comments

    def _record_manual_review(
        self, node: Any, keyword: str, mapping: Mapping[str, Any] | None
    ) -> None:
        """
        Report a ``requires_manual_review`` conversion, so its TODO is counted.

        Every TODO in the output must have a matching entry in stdout and the
        report; this one used to be written to the file only.
        """
        notes = str((mapping or {}).get("notes", "")).strip()
        lineno = getattr(node, "lineno", None)
        self._unconverted_patterns.append(
            UnconvertedPattern(
                pattern_type="rf_manual_review",
                code_snippet="    ".join(
                    [keyword, *(str(a) for a in getattr(node, "args", ()))]
                ),
                line_numbers=(
                    [lineno] if isinstance(lineno, int) and lineno > 0 else None
                ),
                suggested_fix=(
                    "Converted, but the Browser library keyword may behave "
                    "differently: verify it against the page."
                    + (f" ({notes})" if notes else "")
                ),
            )
        )

    def _add_manual_review_comment(
        self, node: KeywordCall, keyword: str, indent: str = "    "
    ) -> list[Comment | KeywordCall]:
        """
        Add TODO comment for keywords that need manual review after conversion.

        Args:
            node: The KeywordCall node
            keyword: The keyword name
            indent: Whitespace indentation to preserve for the new nodes.

        Returns:
            List containing TODO comment and the converted keyword
        """
        converted_keyword = self._convert_keyword(node, keyword, indent)
        self._record_manual_review(node, keyword, KEYWORD_MAPPINGS.get(keyword))
        todo_comment = Comment.from_params(
            comment=f"# TODO: Manually verify this converted keyword - {keyword} conversion may need adjustment",
            indent=indent,
        )

        return [todo_comment, converted_keyword]

    def _convert_keyword(
        self, node: KeywordCall, keyword: str, indent: str = "    "
    ) -> KeywordCall:
        """
        Convert a standard keyword using the mapping table.

        Args:
            node: KeywordCall node to convert
            keyword: The SeleniumLibrary keyword, as in the mapping table
            indent: Whitespace indentation to preserve for the new node.

        Returns:
            Converted KeywordCall node
        """
        new_name, args = self._apply_mapping(keyword, [str(a) for a in node.args])
        assign = list(node.assign) if node.assign else ()
        return mark_processed(
            KeywordCall.from_params(
                name=new_name, args=args, assign=assign, indent=indent
            )
        )
