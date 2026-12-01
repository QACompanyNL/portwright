# Portwright architecture

For contributors. Users start at the [README](../README.md). The stdout format is specified in
[`spec/stdout-contract.md`](../spec/stdout-contract.md), and every Robot Framework mapping is listed in
[`rf-mapping-review.md`](rf-mapping-review.md).

## Design

Portwright converts one file at a time, by rule, with no LLM. Each engine parses the source into a syntax tree,
rewrites what it can convert faithfully, and marks everything else with a TODO comment and an entry in stdout and
the migration report. A last pass in every engine flags any Selenium reference that no rule handled, rather than passing it
through.

`pipeline/converter.py` picks the engine by extension: `.robot` and `.resource` go to the Robot Framework engine,
everything else to the Python engine. It returns the converted code, the unconverted patterns and the conversion
count. A folder run (`cli/main.py`) calls it once per file. The JS/TS engine is a separate npm package with its
own CLI.

## Layout

```
src/portwright/
├── cli/main.py                  # Typer CLI: file and folder runs, stdout
├── pipeline/converter.py        # Picks the engine, returns ConversionResult
├── reporting/                   # UnconvertedPattern, append-only markdown report
├── ast_engine/                  # Python engine (LibCST)
│   ├── transformer.py           # Runs the passes
│   ├── element_tracking.py      # Which names hold a WebElement
│   ├── *_mappings.py            # Imports, locators, keys, waits, statements to remove
│   └── visitors/                # One visitor per concern, plus the residue detector
└── rf_engine/                   # Robot Framework engine (robot.api)
    ├── transformer.py           # Main pass
    ├── keyword_mappings.py      # Mapped and unsupported keywords
    ├── keyword_names.py         # Which SeleniumLibrary keyword a name means
    ├── arguments.py             # Binds arguments as Robot Framework does
    ├── locator_converter.py     # SeleniumLibrary locator → Browser selector
    ├── locator_flow.py          # Locators defined away from the call
    ├── variable_resolver.py     # Variable values, across imported resources
    ├── dependency_analyzer.py   # Resource and variable file imports
    ├── frame_scope.py           # Select Frame scopes
    ├── nested_calls.py          # Calls inside Run Keyword …
    ├── advisory_detector.py     # Flags valid output that may behave differently
    └── residue_detector.py      # Flags SeleniumLibrary calls no rule handled
tests/
├── unit/                        # Engine, CLI and stdout-contract tests
├── fixtures/                    # Input and expected-output pairs (not collected by pytest)
└── rf_probe/                    # Robot Framework mappings run in both libraries (slow)
packages/js/                     # portwright-js: JS/TS engine (jscodeshift), own package and tests
```

## Python engine

Three passes over a LibCST tree:

1. **Main pass.** Import, call, attribute and statement visitors run together. Browser setup becomes three
   statements (start Playwright, launch, new page). `driver.quit()`, `implicitly_wait()`, `time.sleep()` and
   `switch_to.default_content()` are removed.
2. **Properties to calls.** Page properties that are methods in Playwright gain `()` (`title`, `content`).
3. **Teardown.** Cleanup is appended to `tearDown`, `teardown_method`, `cleanup` or `tear_down`.

A residue pass then flags what survived: star-unpacked `find_element(*locator)`, a plain `import selenium…`, a
`By.` reference.

Rules worth knowing:

- Element properties (`.text`, `.size`, `.location`) become calls. This is silent only on names
  `element_tracking.py` knows hold an element (from `find_element(s)`, an element wait, a list index, a loop or
  comprehension variable). Any other receiver is converted and flagged `element_property_receiver`.
- `get_attribute("value")` becomes `input_value()`.
- `WebDriverWait(...).until(EC.x(...))` becomes a locator or `wait_for()` for the conditions in
  `wait_condition_mappings.py`. Other conditions get a TODO and stay as written.
- Selenium exception names become `TimeoutError`/`Error` wherever they are used, not only in the import.
- `with webdriver.Chrome() as driver:` binds `page` instead.
- Frames, windows, alerts, cookies, `ActionChains`, async scripts and window handles and sizes get a TODO with
  guidance.

## Robot Framework engine

Passes, in order: variable collection, frame-scope analysis, the main transform, the advisory detector, the residue
detector.

- **Keyword names** are matched as Robot Framework does (case, spaces, underscores, import alias, suite keywords
  first), in every block, in setups and teardowns, and inside `Run Keyword …` / `Run Keywords`. A nested call that
  cannot stay one call is kept and flagged. `[Template]` is always flagged, since its arguments live in the data
  rows.
- **Arguments** are bound first, positional or `name=value`, against SeleniumLibrary's signatures. A mapping lists
  the arguments it carries over. Any other argument that is not its default, or a `@{list}` that may stand for
  several arguments, comments the call out as `rf_unsupported_argument`. The same applies to `Open Browser` and to
  `Library    SeleniumLibrary` import options.
- **Locators** follow SeleniumLibrary's `ElementFinder`: one strategy table, `strategy:value` and `strategy=value`
  alike, and `//` or `(//` is XPath. A locator without a strategy becomes SeleniumLibrary's default match (id or
  name, plus element-type attributes for links, buttons, images and form fields). `dom`, `jquery`, `sizzle`, an
  unknown strategy and a ` >> ` chain are commented out as `rf_unsupported_locator`.
- **Variables** take their strategy from their value, not their name. Values are read from the file, from imported
  resources and from `Set Variable`, following chains of variables. A variable whose value is unknown is emitted
  without a prefix rather than with a guessed one.
- **Locators written away from the call** (a variable, list or dictionary item, an argument default, a literal
  passed to a suite keyword) are rewritten where they are written when every use is a locator use. With
  `--project-root`, uses in every file of the suite count. A value that looks like a locator but is also used as
  text, or whose use is unknown, stays as written and is reported.
- **Frames.** Browser selectors do not pierce iframes, so `Select Frame` becomes a `>>>` prefix on every locator in
  its scope, nested frames composing left to right, reset at each test or keyword. This is a separate pre-pass
  because the main transform visits a block's body before the statements that precede it.
- **Advisories** annotate output that is valid but may behave differently: strict mode on generic locators, a read
  right after an AJAX action, `attached` vs `visible`, fixed sleeps, clicking an `<option>`, a variable whose name
  says `css` while its value is XPath. They never rewrite.

## JS/TS engine (experimental)

`packages/js/src/ast_engine/transformer.ts` runs a fixed sequence of functions over one jscodeshift tree (babel
parser):

1. Browser setup: `new Builder().forBrowser(x).build()` becomes `chromium.launch()` and `browser.newPage()`.
   `driver.quit()`/`close()` are removed.
2. Locators: `By.<strategy>('literal')` in `findElement(s)` becomes `page.locator(...)`.
3. Waits: `driver.wait(until.elementLocated(...))` becomes a plain locator. Other `until.*` conditions get a TODO.
4. Element methods (`sendKeys` → `fill`, `getText` → `innerText`, …), then inline
   `new Select(x).selectByX(...)` → `selectOption(...)`.
5. Driver methods to page methods.
6. Imports: unused `selenium-webdriver` specifiers are dropped and the Playwright import is added.
7. Fixtures (`mochaFixtures.ts`): see below.
8. TODOs for constructs with no conversion: frames and windows, cookies, unknown `Key.*`, wait conditions,
   `executeScript`, `Select` deselect and option queries, actions, window handles and sizes, a `Builder()` chain
   that configures more than the browser.
9. Residue detector: flags any `findElement(s)` or `By.` reference left over, one TODO per statement.

**Fixtures.** In a Mocha or Jest suite (a top-level `describe` in a file where browser setup was converted), the
suite moves onto `@playwright/test`: `describe` → `test.describe`, `it`/`test` gain `{ page }` when they use it,
and a `beforeEach`/`afterEach` that holds only browser setup or teardown is deleted. A hook that mixes in other
setup, and `before`/`beforeAll`/`after`/`afterAll` (suite-level, while Playwright's `page` is per test), are kept
and flagged `fixture_conversion`. Other runners, such as Cucumber, keep library-mode code.

**Driver references** (`driverTracking.ts`) are recognised by `: WebDriver` annotations on variables, parameters,
properties and getters; by a `getDriver()` call; by a property of that name on any receiver
(`Foo.instance.driver`); and by one level of assignment from one of these. A bare identifier receiver is rewritten
to `page`. Any other receiver (`this.driver`, `this.getDriver()`) keeps its text and only the method changes,
since `page` may not be in scope in a page object.

Known gaps that are not flagged yet are listed in the README.

## Tests

- `tests/unit/`: engine rules, CLI behaviour, and `test_stdout_contract.py`, which holds both engines' real
  output to the stdout spec.
- `tests/fixtures/`: input and expected-output pairs.
- `tests/rf_probe/` (`-m slow`, needs `rfbrowser init`): each mapped keyword runs in SeleniumLibrary and, converted,
  in Browser library against the same page. The converted step must give the same verdict. Accepted differences
  are marked `accepted:` in `known_failures.py` and listed in the mapping review.
- `packages/js/tests/`: vitest, including the same stdout-contract checks.
