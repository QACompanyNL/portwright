# Robot Framework mapping review

Every SeleniumLibrary keyword the converter maps, checked against SeleniumLibrary 6.9.0's source and run against
Browser library 21.1.0 where it checks something. "Paired" names the cases in `tests/rf_probe/test_paired.py`: the same
steps run in both libraries, and the converted one must give the same verdict (`+` passes, `-` fails in SeleniumLibrary).
Arguments are bound before mapping (`arguments.py`), and locators follow SeleniumLibrary's own matching
(`locator_converter.py`); neither is repeated per row.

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
| Execute JavaScript | `Evaluate JavaScript`, marked for manual review | open (`rf_manual_review`) |

### Converted since the first review (PR 4b)

Chosen by use in the suites available (names only): `Input Password` first by far, then checkbox checks, window size
and location waits.

| SeleniumLibrary | Browser library | Paired |
|---|---|---|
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
| Set Window Size | `Set Viewport Size`, marked for manual review (SeleniumLibrary sets the outer window size unless `inner=True`) | open (`rf_manual_review`) |

Still unsupported among those seen in use: `Get WebElements` (returns Selenium objects) and `Set Selenium Speed` (no
Browser equivalent).

`Switch Browser` is no longer mapped: Browser library's browser ids are not SeleniumLibrary's index or alias, so it is
reported as unsupported, like `Open Browser`'s `alias`.

## Acceptance: Juice Shop

A SeleniumLibrary suite for OWASP Juice Shop was migrated twice by a coding agent: once with portwright `main`, once
with these changes. Its suite runs against a real application, so each fix made
by hand is evidence of what the converter got wrong.

Reconverted with the final version and compared with the first run's hand-fixed result, every fix is one of:

| Fix in the first run | Now |
|---|---|
| `id:`/`css:` values in variables (5 files), `headless=false`, `Close Browser` without `ALL`, no click before `Press Keys`, exact-text waits, readonly ignored | converted (often more faithfully than the hand fix: page text as SeleniumLibrary searches it, readonly counted) |
| Cookies and viewport in `New Context` | open: `Add Cookie` is unsupported, `Set Window Size` is marked for review |
| `>> nth=0` on a locator matching every product | accepted difference (strict mode), fails loudly |
| A wait for the captcha before reading it | timing of the application, fails loudly; the original passes without it because SeleniumLibrary is slower |

The second run found no unmarked converter error, needed edits in 4 files instead of 8, and gave the same runtime parity (11
`parity`, 1 known failure, 0 regressions).
