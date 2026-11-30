"""The same test before and after conversion gives the same verdict, or is open.

Each check has a case that passes and a case that fails in SeleniumLibrary, so
a converted check that can no longer fail shows up.
"""

import importlib.util
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from .known_failures import PAIRED
from .support import DATA, convert_body, known

pytestmark = pytest.mark.slow

TITLE = "Title Should Be    "

#: case -> body. "+" must pass in SeleniumLibrary, "-" must fail.
CASES = {
    "+ text be": "Element Text Should Be    id:txt    Hello",
    "- text be": "Element Text Should Be    id:txt    Hell",
    "+ text be ignore case": "Element Text Should Be    id:txt    HELLO    ignore_case=True",
    "- text be named": "Element Text Should Be    locator=id:txt    expected=Nope",
    "+ text be whitespace": "Element Text Should Be    id:loose    Two words here",
    "- text not be": "Element Text Should Not Be    id:txt    Hello",
    "+ contain": "Element Should Contain    id:txt    ell",
    "- contain": "Element Should Contain    id:txt    ELL",
    "+ contain ignore case": "Element Should Contain    id:txt    ELL    ignore_case=True",
    "+ not contain": "Element Should Not Contain    id:txt    xyz",
    "- not contain": "Element Should Not Contain    id:txt    Hello",
    "- not contain named": "Element Should Not Contain    id:txt    expected=Hello",
    "- not contain ignore case": "Element Should Not Contain    id:txt    HELLO    ignore_case=True",
    "+ visible": "Element Should Be Visible    id:txt",
    "- visible": "Element Should Be Visible    id:hid",
    "- not visible": "Element Should Not Be Visible    id:txt",
    "+ not visible hidden": "Element Should Not Be Visible    id:hid",
    "+ not visible absent": "Element Should Not Be Visible    id:nowhere",
    "- not visible by name": "Element Should Not Be Visible    byname",
    "+ enabled": "Element Should Be Enabled    id:inp",
    "- enabled readonly": "Element Should Be Enabled    id:ro",
    "+ disabled readonly": "Element Should Be Disabled    id:ro",
    "- wait enabled readonly": "Wait Until Element Is Enabled    id:ro    1s",
    "- text be hidden": "Element Text Should Be    id:hid    Secret",
    "- contain hidden": "Element Should Contain    id:hid    Secret",
    "+ not contain hidden": "Element Should Not Contain    id:hid    Secret",
    "- enabled": "Element Should Be Enabled    id:off",
    "+ disabled": "Element Should Be Disabled    id:off",
    "- disabled": "Element Should Be Disabled    id:inp",
    "+ page element": "Page Should Contain Element    id:txt",
    "- page element": "Page Should Contain Element    id:nowhere",
    "+ page element hidden": "Page Should Contain Element    id:hid",
    "+ page element limit": "Page Should Contain Element    css:li.item    limit=2",
    "- page element limit": "Page Should Contain Element    css:ul    limit=2",
    "+ page not element": "Page Should Not Contain Element    id:nowhere",
    "- page not element": "Page Should Not Contain Element    id:txt",
    "- page not element by name": "Page Should Not Contain Element    byname",
    "- page not element name=": "Page Should Not Contain Element    name=byname",
    "+ page contains": "Page Should Contain    Hello",
    "- page contains": "Page Should Contain    HELLO",
    "+ page contains hidden": "Page Should Contain    Secret",
    "+ page contains in frame": "Page Should Contain    Framed",
    "+ page not contains": "Page Should Not Contain    Nowhere",
    "- page not contains": "Page Should Not Contain    Hello",
    "- page not contains hidden": "Page Should Not Contain    Secret",
    "- page not contains in frame": "Page Should Not Contain    Framed",
    "- page not contains named": "Page Should Not Contain    text=Hello",
    "+ wait contains": "Wait Until Page Contains    ello    1s",
    "- wait contains": "Wait Until Page Contains    Nowhere    1s",
    "+ wait contains several": "Wait Until Page Contains    Save    1s",
    "+ wait not contains": "Wait Until Page Does Not Contain    Nowhere    1s",
    "- wait not contains": "Wait Until Page Does Not Contain    ello    1s",
    "- wait not contains named": "Wait Until Page Does Not Contain    text=Hello    timeout=1s",
    "+ wait element": "Wait Until Page Contains Element    id:hid    1s",
    "- wait element": "Wait Until Page Contains Element    id:nowhere    1s",
    "+ wait not element": "Wait Until Page Does Not Contain Element    id:nowhere    1s",
    "- wait not element": "Wait Until Page Does Not Contain Element    id:txt    1s",
    "- wait not element by name": "Wait Until Page Does Not Contain Element    byname    1s",
    "+ wait visible": "Wait Until Element Is Visible    id:txt    1s",
    "- wait visible": "Wait Until Element Is Visible    id:hid    1s",
    "+ wait not visible": "Wait Until Element Is Not Visible    id:hid    1s",
    "- wait not visible": "Wait Until Element Is Not Visible    id:txt    1s",
    "+ wait enabled": "Wait Until Element Is Enabled    id:inp    1s",
    "- wait enabled": "Wait Until Element Is Enabled    id:off    1s",
    "+ title": f"{TITLE}Probe",
    "- title": f"{TITLE}Pro",
    "+ location contain": "Location Should Contain    page.html",
    "- location contain": "Location Should Contain    nowhere",
    "+ location contain named": "Location Should Contain    expected=page.html",
    "- location be": "Location Should Be    page.html",
    "+ textfield": "Textfield Value Should Be    id:inp    old",
    "- textfield": "Textfield Value Should Be    id:inp    ol",
    "+ textfield contain": "Textfield Should Contain    id:inp    ol",
    "- textfield contain": "Textfield Should Contain    id:inp    new",
    "+ textarea": "Textarea Value Should Be    id:area    some text",
    "- textarea": "Textarea Value Should Be    id:area    some",
    "+ textarea contain": "Textarea Should Contain    id:area    some",
    "- textarea contain": "Textarea Should Contain    id:area    none",
    "+ input": "Input Text    id:inp    new\nTextfield Value Should Be    id:inp    new",
    "+ input no clear": "Input Text    id:inp    new    clear=False\nTextfield Value Should Be    id:inp    oldnew",
    "+ clear": "Clear Element Text    id:inp\nTextfield Value Should Be    id:inp    ${EMPTY}",
    "+ checkbox": "Select Checkbox    id:box\nUnselect Checkbox    id:box",
    "+ radio": f"Select Radio Button    size    S\n{TITLE}small",
    "+ radio by id": f"Select Radio Button    size    small\n{TITLE}small",
    "+ list value": "Select From List By Value    id:one    v2\nList Selection Should Be    id:one    L2",
    "+ list selection by value": "Select From List By Value    id:one    v2\nList Selection Should Be    id:one    v2",
    "- list selection": "List Selection Should Be    id:one    L2",
    "- list selection two": "Select From List By Label    id:many    L1\nList Selection Should Be    id:many    L1    L2",
    "+ list several": "Select From List By Value    id:many    v1    v2\n${n}=    Get Element Count    css:#many option:checked\nShould Be Equal As Integers    ${n}    2",
    "+ list label several": "Select From List By Label    id:many    L1    L2\n${n}=    Get Element Count    css:#many option:checked\nShould Be Equal As Integers    ${n}    2",
    "+ press text": "Press Keys    id:keys    xyz\nTextfield Should Contain    id:keys    xyz",
    "+ press combination": "Click Element    id:keys\nPress Keys    id:keys    SHIFT+a\nTextfield Should Contain    id:keys    A",
    "+ click": f"Click Element    id:mod\n{TITLE}plain",
    "+ press keys clicks": f"Press Keys    id:mod    a\n{TITLE}plain",
    "+ click modifier": f"Click Element    id:mod    modifier=SHIFT\n{TITLE}shift",
    "+ double click": f"Double Click Element    id:dbl\n{TITLE}plain",
    "+ button by name": f"Click Button    send\n{TITLE}sent",
    "+ button by text": f"Click Button    Send it\n{TITLE}sent",
    "+ link by text": f"Click Link    Save as\n{TITLE}link",
    "- link partial text": "Click Link    link:Save",
    "+ partial link": f"Click Element    partial link:Save\n{TITLE}link",
    "- partial link case": "Click Element    partial link:save as",
    "+ first of several": "Element Text Should Be    css:li.item    first",
    "+ submit": f"Submit Form    id:frm\n{TITLE}submitted",
    "+ submit first form": f"Submit Form\n{TITLE}submitted",
    "- list adds to selection": "Select From List By Label    id:many    L1\nSelect From List By Label    id:many    L2\nList Selection Should Be    id:many    L2",
    "+ password": "Input Password    id:pw    s3\nTextfield Value Should Be    id:pw    s3",
    "+ password variable": "${p}=    Set Variable    s3\nInput Password    id:pw    ${p}\nTextfield Value Should Be    id:pw    s3",
    "+ checkbox selected": "Checkbox Should Be Selected    id:on",
    "- checkbox selected": "Checkbox Should Be Selected    id:box",
    "+ checkbox not selected": "Checkbox Should Not Be Selected    id:box",
    "- checkbox not selected": "Checkbox Should Not Be Selected    id:on",
    "+ radio set to": "Select Radio Button    size    S\nRadio Button Should Be Set To    size    S",
    "- radio set to": "Radio Button Should Be Set To    size    S",
    "+ radio not selected": "Radio Button Should Not Be Selected    size",
    "- radio not selected": "Select Radio Button    size    S\nRadio Button Should Not Be Selected    size",
    "+ wait location contains": "Wait Until Location Contains    page.html    1s",
    "- wait location contains": "Wait Until Location Contains    nowhere    1s",
    "+ wait location is not": "Wait Until Location Is Not    nowhere    1s",
    "- wait location does not contain": "Wait Until Location Does Not Contain    page.html    1s",
    "+ wait element contains": "Wait Until Element Contains    id:txt    ell    1s",
    "- wait element contains hidden": "Wait Until Element Contains    id:hid    Secret    1s",
    "+ wait element does not contain": "Wait Until Element Does Not Contain    id:txt    xyz    1s",
    "- wait element does not contain": "Wait Until Element Does Not Contain    id:txt    Hello    1s",
    "+ selected label": "${l}=    Get Selected List Label    id:one\nShould Be Equal    ${l}    L1",
    "+ selected values": "Select From List By Value    id:many    v1    v2\n${v}=    Get Selected List Values    id:many\nLength Should Be    ${v}    2",
    "+ selected labels none": "${l}=    Get Selected List Labels    id:many\nShould Be Empty    ${l}",
    "- selected label none": "Get Selected List Label    id:many",
    "+ choose file": f"Choose File    id:file    {DATA / 'page.html'}\n${{v}}=    Get Value    id:file\nShould End With    ${{v}}    page.html",
    "+ focus": f"Set Focus To Element    id:focusme\n{TITLE}focused",
    "+ get text": "${t}=    Get Text    id:txt\nShould Be Equal    ${t}    Hello",
    "+ get value": "${t}=    Get Value    id:inp\nShould Be Equal    ${t}    old",
    "+ get attribute": "${t}=    Get Element Attribute    id:inp    value\nShould Be Equal    ${t}    old",
    "+ get href": "${t}=    Get Element Attribute    id:lnk    href\nShould End With    ${t}    saveas",
    "+ get missing attribute": "${t}=    Get Element Attribute    id:inp    data-x\nShould Be Equal    ${t}    ${None}",
    "+ count": "${n}=    Get Element Count    css:li.item\nShould Be Equal As Integers    ${n}    2",
    "- variable absent": "${l}=    Set Variable    id:txt\nPage Should Not Contain Element    ${l}",
    "- return status": "${l}=    Set Variable    id:txt\n${s}=    Run Keyword And Return Status    Element Should Be Visible    ${l}\nShould Not Be True    ${s}",
    "- ignore run keywords": "Run Keyword And Ignore Error    Run Keywords    Click Element    id:mod    AND    Click Element    id:nowhere\nTitle Should Be    Probe",
    "- try": "TRY\n    Click Element    id:mod\nEXCEPT\n    No Operation\nEND\nTitle Should Be    Probe",
}


def body_of(case_id: str) -> str:
    return "\n".join(f"    {line}" for line in CASES[case_id].splitlines())


def converted_body(case_id: str) -> str | None:
    """None when the case is open: there is nothing to compare."""
    result = convert_body(body_of(case_id))
    if result.open_items:
        return None
    return result.code.split("*** Test Cases ***\nT\n", 1)[1].rstrip()


def write_suite(path: Path, start: str, setup: str, bodies: dict[str, str]) -> None:
    lines = [
        "*** Settings ***",
        start,
        f"Suite Setup    {setup}",
        f"Test Setup    Go To    {(DATA / 'page.html').as_uri()}?${{TEST NAME}}",
        (
            "Suite Teardown    Close All Browsers"
            if "Selenium" in start
            else "Suite Teardown    Close Browser    ALL"
        ),
        "",
        "*** Test Cases ***",
    ]
    # a title without variables: cases are numbered, in order
    for number, body in enumerate(bodies.values()):
        lines += [f"C{number}", body]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(path: Path, names: list[str]) -> dict[str, tuple[str, str]]:
    out = path.with_suffix("")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "robot",
            "--outputdir",
            str(out),
            "--loglevel",
            "WARN",
            str(path),
        ],
        capture_output=True,
        timeout=600,
        check=False,
    )
    verdicts = {}
    for test in ET.parse(out / "output.xml").iter("test"):
        status = test.find("status")
        assert status is not None
        number = int(str(test.get("name"))[1:])
        verdicts[names[number]] = (str(status.get("status")), status.text or "")
    return verdicts


@pytest.fixture(scope="session")
def verdicts(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, dict]:
    missing = [
        m for m in ("SeleniumLibrary", "Browser") if not importlib.util.find_spec(m)
    ]
    if missing:
        message = f"not installed: {missing} (uv sync --group rf-browser)"
        if os.environ.get("PORTWRIGHT_REQUIRE_BROWSERS"):
            pytest.fail(message)
        pytest.skip(message)
    tmp = tmp_path_factory.mktemp("paired")
    old = {c: body_of(c) for c in CASES}
    new = {c: b for c in CASES if (b := converted_body(c)) is not None}
    write_suite(
        tmp / "old.robot",
        "Library    SeleniumLibrary    run_on_failure=Nothing",
        "Open Browser    about:blank    headlesschrome",
        old,
    )
    write_suite(
        tmp / "new.robot",
        "Library    Browser    timeout=2s    run_on_failure=${None}",
        "Run Keywords    New Browser    chromium    headless=True    AND    New Page",
        new,
    )
    return run(tmp / "old.robot", list(old)), run(tmp / "new.robot", list(new))


@pytest.mark.parametrize("case_id", CASES)
def test_original_behaves_as_labelled(
    case_id: str, verdicts: tuple[dict, dict]
) -> None:
    """Guards the cases themselves: a mislabelled one proves nothing."""
    status, message = verdicts[0][case_id]
    assert status == ("PASS" if case_id.startswith("+") else "FAIL"), message
    assert "No keyword with name" not in message


@pytest.mark.parametrize("case_id", [known(c, PAIRED) for c in CASES])
def test_converted_gives_the_same_verdict(
    case_id: str, verdicts: tuple[dict, dict]
) -> None:
    if case_id not in verdicts[1]:
        return  # open: the reader is told
    assert verdicts[1][case_id][0] == verdicts[0][case_id][0], verdicts[1][case_id][1]
