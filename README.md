# Portwright: Selenium to Playwright converter

*Part of Migraite, by QA Company.*

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

Portwright converts Selenium tests to Playwright:

- **Robot Framework**: SeleniumLibrary suites → [Browser library](https://robotframework-browser.org/)
- **Python**: Selenium WebDriver → Playwright for Python
- **JS/TS** (experimental): `selenium-webdriver` → Playwright

It is a **deterministic** converter: it parses your tests and rewrites them by rule, with no LLM involved, so the
same input always gives the same output. What it cannot convert faithfully it does not guess at. It leaves a
`# TODO:` comment with guidance, so a converted test never silently does something different from
the original.

## Status

Portwright is at version 0.x: its output and options may still change between releases. Review the converted
tests before you rely on them.

| Source | Target | State |
|---|---|---|
| Robot Framework + SeleniumLibrary | Robot Framework + Browser library | Most mature. Every mapping is checked against SeleniumLibrary's source and run side by side in a real browser ([review](docs/rf-mapping-review.md)) |
| Python + Selenium | Playwright for Python (sync API) | Common WebDriver usage converts; less validated on real suites than Robot Framework. See [known limitations](#known-limitations) |
| JS/TS + `selenium-webdriver` | Playwright for JS/TS | **Experimental**: separate package, built from source, known gaps |

## Install

Requires Python 3.11 or later.

```bash
pip install portwright
# or, without touching your environment:
uv tool install portwright
```

For changes not yet released, install from `main`:
`pip install git+https://github.com/QACompanyNL/portwright.git`.

To run the converted tests you need the target framework, not Portwright:

- Robot Framework: `pip install robotframework-browser && rfbrowser init`
- Python: `pip install playwright && playwright install chromium`

## Quick start

Convert a whole suite:

```bash
portwright convert tests/
```

This writes `tests_playwright/`, a copy of `tests/` with every `.py`, `.robot` and `.resource` file converted and
every other file (data, variables, configs) copied unchanged. Hidden folders, `__pycache__`, `node_modules` and
`venv` are skipped. `tests_playwright/migration_report.md` lists what was converted and what is left, per file.

Then work through what is left:

```bash
grep -rnE "TODO: (\[portwright\]|Manual)" tests_playwright/
```

Most of Portwright's comments start with `TODO: [portwright]`. In Robot Framework files, a keyword left open
starts with `TODO: Manual conversion required` and one marked for review with `TODO: Manually verify`. The pattern
finds all three and skips the TODOs your suite already had.

Other ways to run it:

```bash
portwright convert tests/ converted/                  # choose the output folder
portwright convert tests/login.robot                   # one file → tests/login_playwright.robot
portwright convert tests/login.robot out/login.robot --project-root tests/   # one file of a larger suite
portwright convert tests/ --report reports/migration.md
portwright convert tests/ --verbose                    # also print per-rule counts on stderr
```

For Robot Framework, the suite folder matters: a locator defined in one file (a resource, a variable) and used in
another is only rewritten when Portwright sees both. Converting a folder does that automatically; for single
files, pass `--project-root <suite folder>`.

## Examples

### Robot Framework

Input:

```robot
*** Settings ***
Library    SeleniumLibrary

*** Variables ***
${LOGIN BUTTON}    css:button[type=submit]

*** Test Cases ***
Valid Login
    Open Browser    https://example.com/login    chrome
    Input Text    username    ada
    Input Password    id:password    s3cret
    Click Button    ${LOGIN BUTTON}
    Wait Until Element Is Visible    id:welcome
    Element Text Should Be    id:welcome    Welcome, ada
    Title Should Be    Dashboard
    Execute Async Javascript    window.done()
    [Teardown]    Close Browser
```

Output:

```robot
*** Settings ***
Library    Browser

*** Variables ***
${LOGIN BUTTON}    css=button[type=submit]

*** Test Cases ***
Valid Login
    New Browser    chromium    headless=false
    New Page    https://example.com/login
    Fill Text    xpath=//*[(@id='username' or @name='username')]    ada
    Fill Text    id=password    s3cret
    Click    ${LOGIN BUTTON}
    Wait For Elements State    id=welcome    visible
    Get Text    id=welcome >> visible=true    ==    Welcome, ada
    Get Title    ==    Dashboard
    # TODO: Manual conversion required - SeleniumLibrary keyword not auto-convertible
    #   Original: Execute Async Javascript    window.done()
    #   Reason: Async JavaScript execution. Manual conversion required.
    [Teardown]    Close Browser
```

Some details:

- **Locators without a strategy** (`username`) match by id *or* name, as SeleniumLibrary does. Assuming an id would
  pass on some pages and fail on others.
- **Variables are rewritten from their value** (`css:` → `css=`), not from their name.
- **Headed browser.** `headless=false` is there because SeleniumLibrary opens a visible browser (a
  `headlesschrome`/`headlessfirefox` browser becomes `headless=true`).

### Python

Input:

```python
from selenium import webdriver
from selenium.webdriver.common.by import By


class TestLogin:
    def setup_method(self):
        self.driver = webdriver.Chrome()
        self.driver.implicitly_wait(10)

    def teardown_method(self):
        self.driver.quit()

    def test_login(self):
        self.driver.get("https://example.com/login")
        self.driver.find_element(By.NAME, "username").send_keys("ada")
        self.driver.find_element(By.ID, "password").send_keys("s3cret")
        self.driver.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
        welcome = self.driver.find_element(By.ID, "welcome")
        assert "Welcome" in welcome.text
        assert "Dashboard" in self.driver.title
        self.driver.switch_to.frame("ads")
```

Output:

```python
from playwright.sync_api import sync_playwright, expect


class TestLogin:
    def setup_method(self):
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.page = self.browser.new_page()

    def teardown_method(self):
        self.page.close()
        self.browser.close()
        self.playwright.stop()

    def test_login(self):
        self.page.goto("https://example.com/login")
        self.page.locator('[name="username"]').fill("ada")
        self.page.locator('#password').fill("s3cret")
        self.page.locator('button[type=submit]').click()
        welcome = self.page.locator('#welcome')
        assert "Welcome" in welcome.inner_text()
        assert "Dashboard" in self.page.title()
        # TODO: [portwright] switch_to.frame() — Use page.frame_locator(selector) to work inside frames. See: https://playwright.dev/python/docs/frames
        self.driver.switch_to.frame("ads")
```

`implicitly_wait` and `quit` are gone (Playwright waits for elements by itself, and the teardown closes the
browser), and the frame switch is left for you with a pointer to the Playwright way.

The browser launches headless, Playwright's default, although `webdriver.Chrome()` opens a visible window. To watch
the tests run, change it to `launch(headless=False)`.

## What converts

**Robot Framework.** 78 SeleniumLibrary keywords convert automatically, each reviewed against SeleniumLibrary's
source, with the deliberate differences listed in [docs/rf-mapping-review.md](docs/rf-mapping-review.md). 103 more
have no faithful Browser equivalent. They are commented out with guidance and reported, never converted
approximately. Portwright also:

- Matches keyword names as Robot Framework does, in every block, in setups and teardowns, and inside
  `Run Keyword …`.
- Reads arguments as Robot Framework binds them. It refuses to drop one it cannot carry over.
- Scopes `Select Frame` blocks to the frame.
- Flags behaviour that converts cleanly but may differ in Playwright: strict mode on generic locators, fixed
  sleeps, clicking an `<option>`.

**Python.** Converts:

- All eight `By` strategies.
- Element methods and properties: `send_keys`, `click`, `text`, `get_attribute`, `is_displayed`, and others.
- Navigation and page properties.
- Browser setup and teardown, including `with webdriver.Chrome() as driver:`. Selenium browser options
  (`add_argument`, `headless`, preferences) are removed, and the setup gets a TODO listing them: Playwright takes
  them as `launch()` / `new_context()` arguments.
- `WebDriverWait` with the common expected conditions.
- `Select` single-selection, `Keys.*` → `press()`, `execute_script` → `evaluate()`.
- Selenium exception names.

These get a TODO with guidance instead of a conversion: frames, windows, alerts, cookies, `ActionChains`,
asynchronous scripts, window handles and sizes, and unrecognised wait conditions. A final pass flags any Selenium
reference that survived every rule.

## Known limitations

- **Python element properties on objects of unknown origin.** `.text`, `.size` and `.location` become
  `.inner_text()` and `.bounding_box()`. That happens silently only on names Portwright can see holding an element:
  assigned from `find_element(s)` or a `WebDriverWait`, an index into such a list, or a loop over it. Anything
  else is still converted, because elements returned by your own helpers are common, but it gets a TODO
  (`element_property_receiver`). For example, a `requests` response's `r.text` is converted and flagged, so restore
  it where the object is not an element.
- **Python output uses Playwright's sync API in your existing setup and teardown methods.** It does not
  restructure tests onto `pytest-playwright` fixtures.
- **`--default-prefix` (Robot Framework) changes which elements locators find.** It replaces SeleniumLibrary's
  id-or-name match with one strategy. It exists for suites that relied on a custom default, and it warns when
  used.
- **Single-file runs write `migration_report.md` to the current folder** unless you pass `--report`.

## Using it with a coding agent

Every run prints `key: value` lines on stdout, one block per file, with each unconverted pattern, the original
snippet, a suggested fix and, where known, its line. A folder run ends with a summary block. The format is specified in
[spec/stdout-contract.md](spec/stdout-contract.md), and the tests hold the engines to it.

A coding agent can run `portwright convert`, read stdout, and resolve the TODOs one by one. A useful habit: commit
the raw converted output before touching any TODO, so a reviewer can tell what the converter wrote from what was
changed afterwards.

```
status: success
input: tests/login.robot
output: tests_playwright/login.robot
conversions: 14
unconverted: 1
pattern: unsupported_keyword
snippet: Execute Async Javascript    window.done()
fix: Async JavaScript execution. Manual conversion required.
```

## JS/TS (experimental)

The JS/TS converter is a separate package in [`packages/js`](packages/js), not yet published to npm and not
called by the `portwright` command:

```bash
cd packages/js
npm install && npm run build
node dist/cli/main.js convert login.test.js login_playwright.test.js
```

It converts locators, element and driver methods, browser setup, `Select`, `Key.*` and `driver.wait(until.elementLocated(...))`.
For Mocha and Jest suites, it moves the test onto `@playwright/test` fixtures. It has seen less real-world
validation than the Python and Robot Framework engines, and it has known gaps that it does **not** flag yet:

- `sendKeys('text', Key.ENTER)` becomes `fill('text', Key.ENTER)` instead of a fill followed by a press.
- A CommonJS file can end up mixing `require` with an added `import`.
- `expect` is not imported from `@playwright/test` when the suite used Jest's global `expect`.

- A pattern's `snippet` on stdout can span several lines, which the [stdout contract](spec/stdout-contract.md)
  does not allow.

Read its output closely. Details are in [docs/architecture.md](docs/architecture.md).

## Development

```bash
git clone https://github.com/QACompanyNL/portwright.git
cd portwright
uv sync
./.venv/bin/pytest -q -m "not slow"        # fast tests
uv sync --group rf-browser && ./.venv/bin/rfbrowser init
./.venv/bin/pytest -q -m slow              # Robot Framework mappings run side by side in a browser
```

How the engines work: [docs/architecture.md](docs/architecture.md). Contributions are welcome: see
[CONTRIBUTING.md](CONTRIBUTING.md). Every commit needs a `Signed-off-by` line
([Developer Certificate of Origin](https://developercertificate.org/)), which `git commit -s` adds.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Selenium is a trademark of the Software Freedom Conservancy; Playwright is a trademark of Microsoft. Portwright is
not affiliated with or endorsed by either.

Built with [LibCST](https://libcst.readthedocs.io/), [Robot Framework](https://robotframework.org/),
[jscodeshift](https://github.com/facebook/jscodeshift), [Typer](https://typer.tiangolo.com/) and
[Commander.js](https://github.com/tj/commander.js).
