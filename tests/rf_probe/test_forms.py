"""Places and spellings the converter must handle or mark: blocks, locators, settings."""

import pytest

from portwright.rf_engine.meta_keywords import is_meta_keyword

from .known_failures import FORMS
from .support import BROWSER, SELENIUM, calls, convert, convert_body, known, normalize

pytestmark = pytest.mark.unit

CLICK = "Click Element    id:a"

#: Click Element must not survive, in any position.
BLOCKS = {
    "if": f"    IF    $x\n        {CLICK}\n    END",
    "else": f"    IF    $x\n        No Operation\n    ELSE\n        {CLICK}\n    END",
    "inline if": f"    IF    $x    {CLICK}",
    "inline if else": f"    IF    $x    {CLICK}    ELSE    {CLICK}",
    "inline if assign": "    ${v}=    IF    $x    Get Value    id:a    ELSE    Get Value    id:b",
    "for": f"    FOR    ${{i}}    IN    1\n        {CLICK}\n    END",
    "if in for": f"    FOR    ${{i}}    IN    1\n        IF    $i\n            {CLICK}\n        END\n    END",
    "while": f"    WHILE    True\n        {CLICK}\n    END",
    "try": f"    TRY\n        {CLICK}\n    EXCEPT\n        No Operation\n    END",
    "except": f"    TRY\n        No Operation\n    EXCEPT\n        {CLICK}\n    END",
    "finally": f"    TRY\n        No Operation\n    FINALLY\n        {CLICK}\n    END",
    "group": f"    GROUP    g\n        {CLICK}\n    END",
    "run keywords": f"    Run Keywords    {CLICK}    AND    Reload Page",
    "run keywords prefixed": f"    Run Keywords    SeleniumLibrary.{CLICK}    AND    Reload Page",
    "run keyword if else": f"    Run Keyword If    $x    {CLICK}    ELSE    {CLICK}",
    "spelling underscore": "    Click_Element    id:a",
    "spelling joined": "    ClickElement    id:a",
    "spelling lower": "    click element    id:a",
}

#: The outer keywords that must still be there afterwards.
WRAPPED = {
    "status run keywords": ("Run Keyword And Return Status", "Run Keywords"),
    "ignore run keywords": ("Run Keyword And Ignore Error", "Run Keywords"),
    "wait run keywords": ("Wait Until Keyword Succeeds    3x    1s", "Run Keywords"),
    "if run keywords": ("Run Keyword If    $x", "Run Keywords"),
}


def selenium_only(text: str) -> bool:
    key = normalize(text.split(".")[-1])
    return key in SELENIUM and key not in BROWSER


def locator_left(text: str) -> bool:
    return any(s in text for s in ("id:", "css:", "xpath:", "name:", "link:"))


@pytest.mark.parametrize("case_id", [known(c, FORMS) for c in BLOCKS])
def test_block_is_converted_or_open(case_id: str) -> None:
    result = convert_body(BLOCKS[case_id])
    if result.open_items:
        return
    cells = [c.strip() for line in result.code.splitlines() for c in line.split("    ")]
    assert not [c for c in cells if c and selenium_only(c)]
    assert not [c for c in cells if locator_left(c)]
    if case_id.startswith("inline if"):
        # RF reports "ELSE    Keyword" outside an inline IF as a syntax error
        assert not [
            line
            for line in result.code.splitlines()
            if line.strip().startswith("ELSE    ")
        ]


@pytest.mark.parametrize("case_id", [known(c, FORMS) for c in WRAPPED])
def test_wrapper_keeps_its_run_keywords(case_id: str) -> None:
    outer, inner = WRAPPED[case_id]
    body = f"    {outer}    {inner}    {CLICK}    AND    Input Text    id:b    x"
    result = convert_body(body)
    if result.open_items:
        return
    (call,) = calls(result.code)
    assert is_meta_keyword(call.name.lower())
    assert inner in call.args
    assert "Fill Text" in call.args and "id=b" in call.args


#: Selenium locator -> accepted conversions; empty means it must be open.
LOCATORS: dict[str, tuple[str, ...]] = {
    "id:a": ("id=a",),
    "id=a": ("id=a",),
    "name:a": ('[name="a"]', 'css=[name="a"]'),
    "name=a": ('[name="a"]', 'css=[name="a"]'),
    "class=a": (".a", "css=.a"),
    "class:a b": (),
    "tag=ul": ("ul", "css=ul"),
    "xpath:a": ("xpath=a", "xpath=//a"),
    '//a[@x="y:z"]': ('xpath=//a[@x="y:z"]',),
    "(//a)[1]": ("xpath=(//a)[1]",),
    "css:a:hover": ("css=a:hover",),
    "jquery:a": (),
    "jquery=a": (),
    "sizzle:a": (),
    "dom:document.x": (),
    "identifier:a": ("xpath=//*[(@id='a' or @name='a')]",),
    "identifier=a": ("xpath=//*[(@id='a' or @name='a')]",),
    "data:a": (),
    "data=a": (),
    "element:a": (),
    "custom:a": (),
    "css:a >> b": (),
    "id:a >> css:b": (),
}


@pytest.mark.parametrize("case_id", [known(f"locator {c}", FORMS) for c in LOCATORS])
def test_locator_is_converted_or_open(case_id: str) -> None:
    source = case_id.removeprefix("locator ")
    result = convert_body(f"    Click Element    {source}")
    if result.open_items:
        return
    (call,) = calls(result.code)
    assert call.args[0] in LOCATORS[source]


#: A locator defined away from the call that uses it.
DEFINED = {
    "variable": "*** Variables ***\n${L}    id:a\n*** Keywords ***\nK\n    Click Element    ${L}\n",
    "variable unused here": "*** Variables ***\n${L}    css:.a\n",
    "variable name": "*** Variables ***\n${L}    name:a\n*** Keywords ***\nK\n    Click Element    ${L}\n",
    "list variable": "*** Variables ***\n@{L}    id:a    css:b\n*** Keywords ***\nK\n    Click Element    ${L}[0]\n",
    "dict variable": "*** Variables ***\n&{L}    k=id:a\n*** Keywords ***\nK\n    Click Element    ${L.k}\n",
    "argument default": "*** Keywords ***\nK\n    [Arguments]    ${l}=id:a\n    Click Element    ${l}\n",
    "set variable": "*** Keywords ***\nK\n    ${l}=    Set Variable    id:a\n    Click Element    ${l}\n",
    "set test variable": "*** Keywords ***\nK\n    Set Test Variable    ${l}    id:a\n    Click Element    ${l}\n",
    "var": "*** Keywords ***\nK\n    VAR    ${l}    id:a\n    Click Element    ${l}\n",
    "create list": "*** Keywords ***\nK\n    @{l}=    Create List    id:a\n    Click Element    ${l}[0]\n",
    "return": "*** Keywords ***\nK\n    RETURN    id:a\n",
    "to suite keyword": "*** Keywords ***\nK\n    Helper    id:a\nHelper\n    [Arguments]    ${l}\n    Click Element    ${l}\n",
    "to unknown keyword": "*** Keywords ***\nK\n    Helper    id:a\n",
    "drag target": "*** Keywords ***\nK\n    Drag And Drop    id:a    css:b\n",
}


@pytest.mark.parametrize("case_id", [known(f"defined {c}", FORMS) for c in DEFINED])
def test_defined_locator_is_converted_or_open(case_id: str) -> None:
    result = convert(DEFINED[case_id.removeprefix("defined ")])
    assert result.open_items or not locator_left(result.code), result.code


def test_plain_text_is_not_taken_for_a_locator() -> None:
    code = "*** Variables ***\n${T}    Note: call back\n${U}    http://x\n*** Keywords ***\nK\n    Log    ${T}\n"
    result = convert(code)
    assert not result.open_items
    assert "Note: call back" in result.code and "http://x" in result.code


#: Settings and browser options that must not disappear or go through unread.
OPEN_REQUIRED = {
    "import implicit_wait": "*** Settings ***\nLibrary    SeleniumLibrary    implicit_wait=2\n",
    "import plugins": "*** Settings ***\nLibrary    SeleniumLibrary    plugins=X\n",
    "setup run keywords open browser": "*** Settings ***\nTest Setup    Run Keywords    Open Browser    u    chrome    AND    Click Element    id:a\n",
    "browser variable": "*** Keywords ***\nK\n    Open Browser    u    ${BROWSER}\n",
    "browser variable composed": "*** Variables ***\n${B}    chrome\n*** Keywords ***\nK\n    Open Browser    u    ${B}x\n",
    "browser ie": "*** Keywords ***\nK\n    Open Browser    u    ie\n",
    "browser grid": "*** Keywords ***\nK\n    Open Browser    u    chrome    remote_url=http://grid\n",
    "browser options": '*** Keywords ***\nK\n    Open Browser    u    chrome    options=add_argument("x")\n',
}


@pytest.mark.parametrize("case_id", [known(f"open {c}", FORMS) for c in OPEN_REQUIRED])
def test_setting_is_open(case_id: str) -> None:
    assert convert(OPEN_REQUIRED[case_id.removeprefix("open ")]).open_items


BROWSERS = {
    "headlesschrome": "chromium    headless=true",
    "headlessfirefox": "firefox    headless=true",
    "browser=firefox": "firefox    headless=false",
    "chrome": "chromium    headless=false",
}


@pytest.mark.parametrize("case_id", [known(f"browser {c}", FORMS) for c in BROWSERS])
def test_browser_name(case_id: str) -> None:
    source = case_id.removeprefix("browser ")
    result = convert_body(f"    Open Browser    u    {source}")
    if result.open_items:
        return
    new_browser = calls(result.code)[0]
    assert "    ".join(new_browser.args).lower() == BROWSERS[source]


#: Import options that mean the same in Browser library.
IMPORTS = {
    "5": "timeout=5s",
    "timeout=10 s": "timeout=10 s",
    "run_on_failure=Nothing": "run_on_failure=${None}",
    "implicit_wait=0    run_on_failure=Capture Page Screenshot": "",
}


@pytest.mark.parametrize("case_id", [known(f"import {c}", FORMS) for c in IMPORTS])
def test_import_option(case_id: str) -> None:
    source = case_id.removeprefix("import ")
    result = convert(f"*** Settings ***\nLibrary    SeleniumLibrary    {source}\n")
    assert not result.open_items
    assert f"Library    Browser    {IMPORTS[source]}".rstrip() + "\n" in result.code


def test_browser_from_the_suite_variables() -> None:
    code = "*** Variables ***\n${B}    headlesschrome\n*** Keywords ***\nK\n    Open Browser    u    ${B}\n"
    result = convert(code)
    assert not result.open_items
    assert "New Browser    chromium    headless=true" in result.code


@pytest.mark.parametrize("case_id", [known("close all browsers", FORMS)])
def test_close_all_browsers(case_id: str) -> None:
    result = convert_body("    Close All Browsers")
    (call,) = calls(result.code)
    assert result.open_items or call.args == ["ALL"]
