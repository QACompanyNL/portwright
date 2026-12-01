# Robot Framework keyword mapping

Every SeleniumLibrary keyword Portwright converts, what it becomes in Browser library, and how that was checked:
against SeleniumLibrary 6.9.0's source, and by running the original and the converted step in Browser library
21.1.0. The keywords it does not convert are [listed at the end](#not-converted).

Arguments are bound as Robot Framework binds them before a keyword is mapped, and locators are matched as
SeleniumLibrary matches them (see the [README](../README.md#what-converts)). Neither is repeated per row.

How to read the tables:

- **Paired** names the cases in `tests/rf_probe/test_paired.py`. Each runs the same steps in SeleniumLibrary and,
  converted, in Browser library against the same page, and the two must give the same verdict. The sign is the
  verdict in SeleniumLibrary: `+` a case that passes, `-` one that fails, `±` both.
- **not a check**: the keyword acts or reads but asserts nothing, so there is no verdict to compare.
- **not run**: no paired case yet. **unit tests**: covered by the converter's unit tests only.
- **open**: that form of the keyword (an argument, a value) is not converted. The call is commented out with a TODO
  and reported, as for an unsupported keyword.
- **marked for manual review**: converted, with a `TODO: Manually verify` comment and an `rf_manual_review`
  entry, because the result depends on the page or script.

## Differences kept on purpose

| Difference | Effect | Where it shows |
|---|---|---|
| Browser library's strict mode stays on: a locator matching several elements fails, where SeleniumLibrary takes the first | fails loudly | `+ first of several` |
| Checks with an assertion operator (`Get Text … ==`, `Get Element Count …`) retry for Browser's `retry_assertions_for` (1 s by default); SeleniumLibrary checks once | a check passes if the page reaches the state within that second | all `Get …` checks |
| `Page Should (Not) Contain` searches the page, not its frames as SeleniumLibrary does | `rf_frame_text` advisory where the file, or with `--project-root` any file of the suite, selects frames | `± page contains in frame` |
| `Get Element Attribute` fails on a missing attribute; SeleniumLibrary returns None. Selenium also returns some properties (`href` as an absolute URL, boolean attributes as `true`); Browser returns the attribute as written | fails loudly, or a different value | `+ get missing attribute` |
| A hidden element's text: SeleniumLibrary reads none; Browser reads it. Positive text checks look at visible elements only (`>> visible=true`); `Get Text` and the negative checks read it | `Get Text` returns hidden text; a negative check on hidden text fails loudly | `- text be hidden`, `- contain hidden`, `+ not contain hidden` |
| On a multi-select, `Select From List By …` adds to the selection; `Select Options By` replaces it | **a later selection check can pass where it failed** | `- list adds to selection` |
| `Input Text` types with key events; `Fill Text` sets the value with an input event | handlers on key events do not run | — |
| Explicit locator strategies are not limited to the keyword's element type (`Click Link    id:x` on a `div`) | the converted step may act on an element SeleniumLibrary refuses | — |

## Mappings

| SeleniumLibrary | Browser library | Paired |
|---|---|---|
| Close Browser | `Close Browser` (current) | not a check |
| Close All Browsers | `Close Browser    ALL` | form test |
| Get Location | `Get Url` | not a check |
| Get Title | `Get Title` | not a check |
| Go To | `Go To` | every case (test setup) |
| Go Back | `Go Back` | not a check |
| Reload Page | `Reload` | not a check |
| Input Text | `Fill Text`; `clear=False` open (Browser types before the text) | `+ input`, `+ input no clear` |
| Clear Element Text | `Clear Text` | `+ clear` |
| Press Key | `Press Keys`, the key as SeleniumLibrary sends it | unit tests |
| Press Keys | `Click`, then one `Keyboard Key    press` per key on the focus, as SeleniumLibrary clicks and then sends keys to the active element; `None` locator: `Keyboard Key`. A step that depends on where the click lands (a slider) can still end differently, as it does between runs of the original | `+ press text`, `+ press combination`, `+ press keys clicks` |
| Click Element | `Click`; modifiers: `Click With Options` | `+ click`, `+ click modifier` |
| Click Button | `Click`, default match on input or button | `+ button by name`, `+ button by text` |
| Click Link | `Click`, default match on a link | `+ link by text`, `- link partial text` |
| Click Image | `Click`, default match on image or input | not run (same route as Click Button) |
| Double Click Element | `Click With Options    clickCount=2` | `+ double click` |
| Select From List By Value / Label / Index | `Select Options By` | `+ list value`, `+ list several`, `+ list label several`, `- list adds to selection` |
| Select Checkbox / Unselect Checkbox | `Check Checkbox` / `Uncheck Checkbox` | `+ checkbox` |
| Select Radio Button | `Check Checkbox` on SeleniumLibrary's radio match (group name, value or id) | `+ radio`, `+ radio by id` |
| Submit Form | `Evaluate JavaScript`: Selenium's submit (event, then the form's submit); first form without a locator | `+ submit`, `+ submit first form` |
| Get Text | `Get Text` (hidden text: see above) | `+ get text` |
| Get Value | `Get Property    value` | `+ get value` |
| Get Element Attribute | `Get Attribute`, or `Get Property` for DOM properties | `+ get attribute`, `+ get href`, `+ get missing attribute` |
| Get Element Count | `Get Element Count` | `+ count` |
| Wait Until Element Is Visible | `Wait For Elements State    visible` | `± wait visible` |
| Wait Until Element Is Not Visible | `Wait For Elements State    hidden` (absent passes, as in SeleniumLibrary) | `± wait not visible` |
| Wait Until Element Is Enabled | `Wait For Condition    Element States    validate` enabled and not readonly | `± wait enabled`, `- wait enabled readonly` |
| Wait Until Page Contains | `Wait For Elements State` on the page text (hidden text counts) `attached` | `± wait contains`, `+ wait contains several` |
| Wait Until Page Does Not Contain | the same, `detached` | `± wait not contains` |
| Wait Until Page Contains Element | `Wait For Elements State    attached`; `limit` open | `± wait element` |
| Wait Until Page Does Not Contain Element | `Wait For Elements State    detached`; `limit` open | `± wait not element` |
| Page Should Contain | `Get Element Count` on the page text `== 1` | `± page contains`, `+ page contains hidden` |
| Page Should Not Contain | the same, `== 0` | `± page not contains`, `- page not contains hidden` |
| Page Should Contain Element | `Get Element Count    > 0` (presence, hidden counts); `limit`: `==` | `± page element`, `+ page element hidden`, `± page element limit` |
| Page Should Not Contain Element | `Get Element Count    == 0` | `± page not element` |
| Element Should Be Visible / Not Be Visible | `Get Element States    *=` / `not contains    visible` | `± visible`, `- not visible`, `+ not visible hidden`, `+ not visible absent` |
| Element Should Be Enabled | `Get Element States    validate` enabled and not readonly | `± enabled`, `- enabled readonly` |
| Element Should Be Disabled | `Get Element States    validate` disabled or readonly | `± disabled`, `+ disabled readonly` |
| Element Text Should Be | `Get Text    … >> visible=true    ==` | `± text be`, `+ text be whitespace`, `- text be hidden` |
| Element Text Should Not Be | `Get Text    !=` | `- text not be` |
| Element Should Contain | `Get Text    … >> visible=true    *=` | `± contain`, `- contain hidden` |
| Element Should Not Contain | `Get Text    not contains` | `± not contain`, `+ not contain hidden` |
| Location Should Be / Contain | `Get Url    ==` / `*=` | `- location be`, `± location contain` |
| Title Should Be | `Get Title    ==` | `± title` |
| Textfield Value Should Be / Should Contain | `Get Property    value    ==` / `*=` | `± textfield`, `± textfield contain` |
| Textarea Value Should Be / Should Contain | `Get Property    value    ==` / `*=` | `± textarea`, `± textarea contain` |
| List Selection Should Be | selected labels or values, any order, equal the expected ones | `+ list value`, `+ list selection by value`, `- list selection`, `- list selection two` |
| Capture Page Screenshot / Capture Element Screenshot | `Take Screenshot` | not a check |
| Mouse Over | `Hover` | not run |
| Drag And Drop | `Drag And Drop`, both locators converted | not run |
| Drag And Drop By Offset | `Drag And Drop Relative To` | not run |
| Scroll Element Into View | `Scroll To Element` | not a check |
| Execute JavaScript | `Evaluate JavaScript`, marked for manual review | not run |
| Input Password | `Fill Secret    $name` / `%NAME` for a variable (Browser does not log it); a literal: `Fill Text`; a composed value or `clear=False`: open | `+ password`, `+ password variable` |
| Checkbox Should Be Selected / Not Be Selected | `Get Checkbox State    ==    checked` / `unchecked` | `± checkbox selected`, `± checkbox not selected` |
| Radio Button Should Be Set To | `Get Property` of the group's checked radio `value    ==` (none checked fails) | `± radio set to` |
| Radio Button Should Not Be Selected | `Get Element Count` of the group's checked radios `== 0` | `± radio not selected` |
| Wait Until Location Contains / Is / Is Not / Does Not Contain | `Wait For Condition    Url    *=` / `==` / `!=` / `not contains` | `± wait location contains`, `+ wait location is not`, `- wait location does not contain` |
| Wait Until Element Contains | `Wait For Condition    Text    … >> visible=true    *=` | `+ wait element contains`, `- wait element contains hidden` |
| Wait Until Element Does Not Contain | `Wait For Condition    Text    not contains` | `± wait element does not contain` |
| Get Selected List Labels / Values | `Get Selected Options    label` / `value` (empty when none is selected) | `+ selected values`, `+ selected labels none` |
| Get Selected List Label / Value | the same, failing when none is selected, then its first item when assigned (two calls) | `+ selected label`, `- selected label none` |
| Choose File | `Upload File By Selector` | `+ choose file` |
| Set Focus To Element | `Focus` | `+ focus` |
| Set Window Size | `Set Viewport Size`, marked for manual review (SeleniumLibrary sets the outer window size unless `inner=True`) | not run |

`Open Browser` becomes `New Browser` and `New Page`. `Select Frame` and `Unselect Frame` are not converted to
keywords: the frame becomes a `>>>` prefix on every locator in its scope.

## Not converted

These keywords have no faithful Browser library equivalent. Each call is commented out with a TODO that names the
Browser keyword to use where there is one, and is reported as `unsupported_keyword`.

| Area | Keywords | Browser library instead |
|---|---|---|
| Alerts | Alert Should Be Present, Alert Should Not Be Present, Handle Alert, Input Text Into Alert | `Handle Future Dialogs`, set up before the alert opens |
| Windows and tabs | Switch Window, Close Window, Get Window Handles, Get Window Identifiers, Get Window Names, Get Window Titles | `Switch Page`, `Close Page`, `Get Page Ids` |
| Window size and position | Maximize Browser Window, Minimize Browser Window, Get Window Size, Get Window Position, Set Window Position | `Set Viewport Size`, `Get Viewport Size` |
| Browsers and sessions | Switch Browser, Create Webdriver, Get Browser Aliases, Get Browser Ids, Get Session Id | `Switch Browser` with the id `New Browser` returns (not SeleniumLibrary's index or alias) |
| Cookies | Add Cookie, Get Cookie, Get Cookies, Delete Cookie, Delete All Cookies | Browser library's cookie keywords |
| Timeouts and speed | Set Selenium Speed, Set Selenium Timeout, Set Selenium Implicit Wait, Set Browser Implicit Wait, Set Selenium Page Load Timeout, Get Selenium Speed, Get Selenium Timeout, Get Selenium Implicit Wait, Get Selenium Page Load Timeout | `Set Browser Timeout`; Browser has no speed setting |
| Waits | Wait For Condition, Wait For Expected Condition | rewrite by hand |
| JavaScript | Execute Async Javascript, Execute Javascript (written with a lower-case `s`) | `Evaluate JavaScript` |
| Mouse | Mouse Down, Mouse Up, Mouse Down On Image, Mouse Down On Link, Mouse Out, Open Context Menu, Click Element At Coordinates, Simulate Event | `Hover`, then `Mouse Button` |
| Frames | Current Frame Should Contain, Current Frame Should Not Contain, Frame Should Contain, Drag And Drop Across Frames | locators with a `>>>` frame prefix |
| Presence of an element type | Page Should Contain / Not Contain Button, Link, Image, Checkbox, Radio Button, Textfield, List | `Get Element Count` on a selector for that element type |
| Element state and geometry | Element Should Be Focused, Element Attribute Value Should Be, Get Element Size, Get Horizontal Position, Get Vertical Position, Get CSS Property Value, Get Dom Attribute, Get Property | `Get Element States`, `Get Attribute`/`Get Property`, `Get BoundingBox`, `Get Style` |
| Lists | Select All From List, Unselect From List By Label / Value / Index, Unselect All From List, Get List Items, List Should Have No Selections | rewrite by hand |
| Tables | Get Table Cell, Table Should Contain, Table Cell Should Contain, Table Column / Footer / Header / Row Should Contain | rewrite by hand |
| Page source and logging | Get Source, Log Source, Log Location, Log Title, Get All Links, Get Locations | `Get Page Source`, `Get Url`, `Get Title` with `Log` |
| Elements as Selenium objects | Get WebElement, Get WebElements, Assign Id To Element, Cover Element | rewrite by hand |
| Library configuration | Add Location Strategy, Remove Location Strategy, Register Keyword To Run On Failure, Set Screenshot Directory, Get Action Chain Delay, Set Action Chain Delay | Browser's own settings; `Take Screenshot` takes a file name |
| Other | Print Page As Pdf | Browser library's PDF keyword |

`Get Property` and `Get Dom Attribute` are SeleniumLibrary keywords; use Browser's `Get Property` or
`Get Attribute`, which take a Browser selector.

## Real-world validation: Juice Shop

A SeleniumLibrary suite for OWASP Juice Shop, which runs against the real application, was converted by a coding
agent, fixed by hand until it passed, and run in both libraries. Each hand fix shows something the converter got
wrong, so the fixes were turned into converter changes and the suite was converted again:

| Hand fix | Now |
|---|---|
| `id:`/`css:` values in variables (5 files), `headless=false`, `Close Browser` without `ALL`, no click before `Press Keys`, exact-text waits, readonly ignored | converted, often more faithfully than the hand fix (page text searched as SeleniumLibrary does, readonly counted) |
| Cookies and viewport in `New Context` | still open: `Add Cookie` is unsupported, `Set Window Size` is marked for review |
| `>> nth=0` on a locator matching every product | accepted difference (strict mode): fails loudly |
| A wait for the captcha before reading it | application timing: fails loudly. The original passes without it because SeleniumLibrary is slower |

The new conversion had no error that the converter did not mark, needed hand edits in 4 files instead of 8, and
gave the same results in both libraries (11 tests the same, 1 known failure, no regressions).
