"""Arguments are bound as Robot Framework binds them, and none is dropped unseen."""

import importlib.util
from datetime import timedelta

import pytest
from robot.utils import timestr_to_secs

from portwright.rf_engine.arguments import (
    SIGNATURES,
    CannotConvert,
    bind,
    is_default,
    select,
)
from portwright.rf_engine.keyword_mappings import (
    KEYWORD_MAPPINGS,
    SELENIUM_KEYS,
    press_keys_sequence,
)
from portwright.rf_engine.transformer import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


def convert(body: str) -> tuple[str, list[str]]:
    transformer = RobotFrameworkTransformer()
    out = transformer.convert_code(
        f"*** Settings ***\nLibrary    SeleniumLibrary\n\n*** Test Cases ***\nT\n{body}\n"
    )
    types = [p.pattern_type for p in transformer.get_unconverted_patterns()]
    return out.split("T\n", 1)[1].rstrip(), types


class TestSignatures:
    def test_every_mapping_has_a_signature_and_names_real_arguments(self) -> None:
        for keyword, mapping in KEYWORD_MAPPINGS.items():
            names = {p.name for p in SIGNATURES[keyword]}
            used = {u.lstrip("*") for u in mapping.get("uses", ())}
            assert used <= names, keyword
            assert set(mapping.get("named", {})) <= names, keyword
            assert set(mapping.get("locators", ())) <= names, keyword

    @pytest.mark.skipif(
        not importlib.util.find_spec("SeleniumLibrary"),
        reason="SeleniumLibrary not installed (uv sync --group rf-browser)",
    )
    def test_signatures_are_seleniumlibrary_s(self) -> None:
        from robot.running.testlibraries import TestLibrary

        library = TestLibrary.from_name("SeleniumLibrary")
        actual = {k.name.lower(): k.args for k in library.keywords}
        actual["seleniumlibrary"] = library.init.args
        for keyword, params in SIGNATURES.items():
            args = actual[keyword.lower()]
            positional = [p for p in params if not p.varargs]
            assert [p.name for p in positional] == list(args.positional), keyword
            for p in positional:
                default = args.defaults.get(p.name, "REQUIRED")
                if isinstance(default, timedelta):
                    assert timestr_to_secs(str(p.default)) == default.total_seconds()
                else:
                    assert p.default == default, keyword
            varargs = [p.name for p in params if p.varargs]
            assert varargs == ([args.var_positional] if args.var_positional else [])

    @pytest.mark.skipif(
        not importlib.util.find_spec("selenium"),
        reason="selenium not installed (uv sync --group rf-browser)",
    )
    def test_key_names_are_selenium_s(self) -> None:
        from selenium.webdriver.common.keys import Keys

        assert set(SELENIUM_KEYS) == {k for k in dir(Keys) if k.isupper()}


class TestBind:
    def test_named_and_positional_are_one_form(self) -> None:
        a = bind("Element Should Contain", ["id:a", "x", "message=m"])
        b = bind("Element Should Contain", ["locator=id:a", "expected=x"])
        assert a.values == {"locator": "id:a", "expected": "x", "message": "m"}
        assert b.values == {"locator": "id:a", "expected": "x"}

    def test_an_unknown_name_is_text(self) -> None:
        bound = bind("Page Should Contain", ["text=Hello"])
        assert bound.values == {"text": "Hello"}
        bound = bind("Page Should Contain", ["css=Hello"])
        assert bound.values == {"text": "css=Hello"}

    def test_an_escaped_equals_sign_is_text(self) -> None:
        bound = bind("Element Should Contain", ["id:a", "message\\=x"])
        assert bound.values["expected"] == "message\\=x"

    @pytest.mark.parametrize(
        ("keyword", "args"),
        [
            ("Element Should Contain", ["locator=id:a", "x"]),  # positional after named
            ("Element Should Contain", ["id:a", "x", "expected=y"]),  # given twice
            ("Element Should Contain", ["@{args}"]),  # how many?
            ("Click Element", ["&{kwargs}"]),
            ("Element Should Contain", ["id:a"]),  # expected missing
            ("Get Text", ["id:a", "extra"]),  # too many
        ],
    )
    def test_what_robot_framework_could_not_bind_is_open(
        self, keyword: str, args: list[str]
    ) -> None:
        with pytest.raises(CannotConvert):
            bind(keyword, args)

    def test_a_list_can_fill_the_extra_arguments(self) -> None:
        bound = bind("Select From List By Value", ["id:s", "@{values}"])
        assert bound.varargs == ["@{values}"]

    @pytest.mark.parametrize(
        ("value", "default", "expected"),
        [
            ("None", None, True),
            ("${None}", None, True),
            ("x", None, False),
            ("True", True, True),
            ("${TRUE}", True, True),
            ("False", True, False),
            ("no", False, True),
            ("TRACE", "TRACE", True),
        ],
    )
    def test_default_values(self, value: str, default: object, expected: bool) -> None:
        assert is_default(value, default) is expected

    def test_an_argument_neither_used_nor_named_is_open(self) -> None:
        bound = bind("Element Should Contain", ["id:a", "x", "ignore_case=True"])
        with pytest.raises(CannotConvert, match="ignore_case"):
            select(bound, ("locator", "expected"), {"message": "message"})

    def test_a_skipped_argument_takes_its_default(self) -> None:
        bound = bind("Page Should Contain Element", ["id:a", "limit=2"])
        assert select(bound, ("locator", "message", "limit"), {}) == [
            "id:a",
            "${None}",
            "2",
        ]


class TestConversion:
    @pytest.mark.parametrize(
        ("call", "expected"),
        [
            (
                "Element Text Should Be    locator=id:a    expected=x",
                "Get Text    id=a >> visible=true    ==    x",
            ),
            (
                "Element Should Contain    id:a    x    m",
                "Get Text    id=a >> visible=true    *=    x    message=m",
            ),
            (
                "Element Should Contain    id:a    x    ignore_case=False",
                "Get Text    id=a >> visible=true    *=    x",
            ),
            (
                "Page Should Contain    Hi    loglevel=WARN",
                "Get Element Count    xpath=/html[contains(., 'Hi')]    ==    1",
            ),
            ("Input Text    id:a    t    clear=True", "Fill Text    id=a    t"),
            (
                "Click Element    id:a    modifier=CTRL+SHIFT",
                "Click With Options    id=a    left    Control    Shift",
            ),
            ("Click Element    id:a    False", "Click    id=a"),
            ("Drag And Drop    id:a    css:b", "Drag And Drop    id=a    css=b"),
            (
                "Select From List By Label    id:s    A    B",
                "Select Options By    id=s    label    A    B",
            ),
            (
                "Page Should Contain Element    css:li    limit=2",
                "Get Element Count    css=li    ==    2",
            ),
            (
                "Wait Until Page Contains Element    id:a    5    gone",
                "Wait For Elements State    id=a    attached    timeout=5s    message=gone",
            ),
            ("Press Key    id:a    \\\\13", "Press Keys    id=a    Enter"),
            ("Press Key    id:a    ab", "Press Keys    id=a    a    b"),
            ("Press Keys    None    RETURN", "Keyboard Key    press    Enter"),
            (
                "Open Browser    u    headlessfirefox",
                "New Browser    firefox    headless=true\n    New Page    u",
            ),
            (
                "Open Browser    browser=chrome    url=u",
                "New Browser    chromium    headless=false\n    New Page    u",
            ),
            (
                "Open Browser    u",
                "New Browser    firefox    headless=false\n    New Page    u",
            ),
        ],
    )
    def test_converted(self, call: str, expected: str) -> None:
        out, types = convert(f"    {call}")
        assert expected in out
        assert "rf_unsupported_argument" not in types

    @pytest.mark.parametrize(
        "call",
        [
            "Element Should Contain    id:a    x    ignore_case=True",
            "Element Text Should Be    id:a    x    ignore_case=${ic}",
            "Click Element    id:a    action_chain=True",
            "Click Element    id:a    modifier=FN",
            "Input Text    id:a    t    clear=False",
            "Wait Until Page Contains Element    id:a    limit=2",
            "Select From List By Value    id:s",
            "Press Keys    id:a    ${keys}",
            "Press Keys    None    a    b",
            "Press Keys    id:a    CTRL+.",
            "Press Keys    id:a    NULL",
            "Open Browser    u    ${BROWSER}",
            "Open Browser    u    ie",
            "Open Browser    u    chrome    alias=main",
            "Open Browser    u    chrome    remote_url=http://grid:4444",
            "Element Should Contain    @{args}",
        ],
    )
    def test_open(self, call: str) -> None:
        out, types = convert(f"    {call}")
        assert types == ["rf_unsupported_argument"]
        assert out.startswith("    # TODO: Manual conversion required")
        assert f"#   Original: {call}" in out

    def test_import_options_are_open(self) -> None:
        transformer = RobotFrameworkTransformer()
        out = transformer.convert_code(
            "*** Settings ***\nLibrary    SeleniumLibrary    timeout=10    implicit_wait=2    AS    SL\n"
        )
        assert "Library    Browser    AS    SL" in out
        assert "import option 'implicit_wait=2' is not converted" in out
        assert [p.pattern_type for p in transformer.get_unconverted_patterns()] == [
            "rf_unsupported_argument"
        ]

    def test_a_fixture_that_cannot_be_converted_stays_and_is_flagged_once(self) -> None:
        code = (
            "*** Settings ***\nLibrary    SeleniumLibrary\n"
            "Test Teardown    Element Should Contain    id:a    x    ignore_case=True\n"
        )
        transformer = RobotFrameworkTransformer()
        out = transformer.convert_code(code)
        assert (
            "Test Teardown    Element Should Contain    id:a    x    ignore_case=True"
            in out
        )
        assert [p.pattern_type for p in transformer.get_unconverted_patterns()] == [
            "rf_unsupported_argument"
        ]

    def test_a_nested_call_that_cannot_be_converted_is_flagged(self) -> None:
        out, types = convert(
            "    Run Keyword And Ignore Error    Element Should Contain    id:a    x    ignore_case=True"
        )
        assert types == ["rf_selenium_residue"]
        assert "Element Should Contain    id:a    x    ignore_case=True" in out

    def test_list_selection_compares_labels_or_values_as_variables(self) -> None:
        out, types = convert("    List Selection Should Be    id:s    A    ${b}")
        assert not types
        assert "Create List    A    ${b}" in out
        assert (
            "Should Be True    sorted($expected_selection) in "
            "(sorted($selected_labels), sorted($selected_values))"
        ) in out


@pytest.mark.parametrize(
    ("keys", "presses"),
    [
        (["xyz"], ["x", "y", "z"]),
        (["E+N"], ["E", "N"]),
        (["CTRL+a"], ["Control+KeyA"]),
        (["SHIFT+a"], ["Shift+KeyA"]),
        (["CTRL+A"], ["Control+Shift+KeyA"]),
        (["CTRL+1"], ["Control+Digit1"]),
        (["ALT+ARROW_DOWN"], ["Alt+ArrowDown"]),
        (["ALT", "ARROW_DOWN"], ["Alt", "ArrowDown"]),
        (["ESC"], ["Escape"]),
        (["+"], ["+"]),
        (["a+"], ["a"]),
    ],
)
def test_press_keys_follow_seleniumlibrary(keys: list[str], presses: list[str]) -> None:
    assert press_keys_sequence(keys) == presses
