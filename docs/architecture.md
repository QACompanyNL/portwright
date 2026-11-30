# Portwright architecture and engine notes

For contributors. Users start at the [README](../README.md); the stdout format is in
[`spec/stdout-contract.md`](../spec/stdout-contract.md), and every Robot Framework mapping is reviewed in
[`rf-mapping-review.md`](rf-mapping-review.md).

## Design

### Design Philosophy

`portwright` is a **deterministic converter**, per file or per folder, not an end-to-end migration orchestrator. It converts what it can convert faithfully, marks everything else with a `# TODO: [portwright]` comment, and prints machine-parseable stdout. A person or a coding agent then works through the TODOs and the append-only `migration_report.md`.

The tool never calls LLMs. It produces machine-parseable stdout so the agent can decide what to do next.

### Three-Pass Transformation (Python)

1. **Pass 1: Main Transformation** — All visitors run (imports, calls, attributes, statements)
2. **Pass 2: Property Wrapping** — Wraps properties that need method calls (`title()`, `content()`)
3. **Pass 3: Teardown Generation** — Adds cleanup code to teardown methods

### Project Structure

```
portwright/
├── src/portwright/
│   ├── cli/
│   │   └── main.py              # CLI entrypoint; machine-parseable stdout
│   ├── ast_engine/              # Python AST transformer (LibCST, 3-pass)
│   │   ├── transformer.py       # Main orchestrator
│   │   ├── import_mappings.py   # Import conversion rules; Selenium exception name mappings
│   │   ├── locator_mappings.py  # Locator conversion rules
│   │   ├── cleanup_mappings.py  # Cleanup rules
│   │   ├── key_mappings.py      # Selenium Keys.* → Playwright key name mappings
│   │   ├── wait_condition_mappings.py  # expected_conditions → locator/wait conversion
│   │   └── visitors/            # AST transformation visitors
│   │       ├── import_visitor.py
│   │       ├── call_visitor.py
│   │       ├── attribute_visitor.py
│   │       ├── statement_visitor.py
│   │       ├── property_call_visitor.py
│   │       ├── exception_name_visitor.py
│   │       ├── teardown_visitor.py
│   │       └── residue_detector_visitor.py  # Final catch-all: flags Selenium residue no other pass caught
│   ├── rf_engine/               # Robot Framework transformer
│   │   ├── transformer.py       # RF AST transformer
│   │   ├── keyword_mappings.py  # Keyword mappings
│   │   ├── locator_converter.py # Locator strategies
│   │   ├── dependency_analyzer.py  # RF file dependency graph builder
│   │   ├── unsupported.py       # Unsupported keyword handling
│   │   ├── prefix_utils.py      # Shared library-prefix stripping
│   │   └── residue_detector.py  # Final catch-all: flags SL keywords no other pass caught
│   ├── pipeline/                # Single-file conversion pipeline
│   │   └── converter.py         # Orchestrates AST transformation
│   ├── reporting/               # Report generation
│   │   ├── models.py            # UnconvertedPattern dataclass
│   │   └── report_writer.py     # Append-only markdown report writer
│   └── utils/                   # (empty placeholder package)
├── tests/
│   ├── unit/                    # Unit tests
│   │   ├── test_transformer*.py
│   │   └── test_rf_*.py
│   ├── fixtures/                # Input/expected output pairs
│   └── output/                  # Integration test artifacts
├── packages/js/                 # portwright-js — separate npm package, JS/TS engine (not yet published)
│   ├── src/
│   │   ├── cli/main.ts           # Commander CLI; same stdout contract
│   │   ├── ast_engine/           # jscodeshift (babel AST), fixed function pipeline
│   │   │   ├── transformer.ts    # Main orchestrator — see CLAUDE.md for the exact pass list
│   │   │   ├── astHelpers.ts     # isDriverReference, quote handling, TODO-comment attachment
│   │   │   ├── driverTracking.ts # Generalized WebDriver-reference recognition
│   │   │   ├── residueDetector.ts # Final catch-all pass
│   │   │   └── *MethodMappings.ts / *Mappings.ts  # Locator/element/driver/key/import/TODO mapping tables
│   │   ├── pipeline/converter.ts
│   │   └── reporting/            # TypeScript mirror of the Python stdout/report-writer contract
│   ├── tests/
│   ├── package.json
│   └── tsconfig.json
├── AGENTS.md                    # Development guidelines
└── CLAUDE.md                    # Guidance for Claude Code
```

## Robot Framework engine

Keyword names are matched as Robot Framework does (case, spaces, underscores, import alias), in every block (`IF`, `FOR`, `WHILE`, `TRY`, `GROUP`) and inside `Run Keyword …` / `Run Keywords`. A final pass (`rf_engine/residue_detector.py`) flags every SeleniumLibrary call that was not processed. `[Setup]`/`[Teardown]` and the settings-table `Suite/Test Setup/Teardown` fixtures are converted (name, locator, argument transforms), except a keyword without an equivalent and `Open Browser`, which are flagged; `[Template]` is always flagged, since its arguments live in the test body's data rows. An inline `IF` becomes a block.

Every mapping is reviewed against SeleniumLibrary's source in [docs/rf-mapping-review.md](rf-mapping-review.md), with a browser test that runs the original and the converted step side by side, and the differences kept on purpose.

Arguments are read as Robot Framework binds them, positional or `name=value`. A call with an argument the conversion cannot carry over (`ignore_case`, `Open Browser` options or a browser not known before the run, a `Library    SeleniumLibrary` import option other than `timeout` and a disabled `run_on_failure`, a `@{list}` standing for several arguments) is commented out and reported as `rf_unsupported_argument`; it is never converted without that argument.

Locators are matched as SeleniumLibrary matches them: a locator without a strategy finds an element by id or name (and for `Click Link`, `Click Button`, `Click Image` and form keywords also by the attributes SeleniumLibrary checks for that element type); `link:`/`partial link:` match links only, case-sensitively. A strategy with no Browser equivalent (`jquery`, `dom`, a custom strategy) or a ` >> ` chain is commented out and reported as `rf_unsupported_locator`. `--default-prefix` overrides the default match.

A locator written away from the call (a variable, list or dictionary item, an argument default, a literal passed to the suite's own keyword) is rewritten where it is written when everything that reads it uses it as a locator. With `--project-root <suite folder>` uses in every file of the suite count; otherwise only the converted file's own. A value that looks like a SeleniumLibrary locator but is also used as text, or whose use is not known, is left as written and reported as `rf_unsupported_locator` where it is defined.

## JS/TS engine (experimental)

### v1 scope: in-place API conversion

v1 converts locators, element/driver methods, browser init/teardown, `Select` dropdowns, recognized `Key.*` constants, and `driver.wait(until.elementLocated/elementsLocated(...))` waits — all **in place**, targeting Playwright's plain library-mode API (`chromium.launch()`/`page.goto(...)`). It deliberately does **not** restructure the surrounding test framework into `@playwright/test` fixtures (`beforeEach`/`it()` → `test({ page })`) on its own — see "v2: `@playwright/test` fixture lift" below for the pass that does. Any runner not covered by that pass (Cucumber, or v1 conversion alone) leaves the surrounding test framework completely intact.

### JS/TS (selenium-webdriver → Playwright, v1)

- **100% locator strategy coverage** (8/8, same strategies as Python: id, name, className, tagName, css, xpath, linkText, partialLinkText)
- **Real conversions**: element methods (`sendKeys`→`fill`, `click`, `getText`→`innerText`, `getAttribute("value")`→`inputValue()`, `isDisplayed`→`isVisible`, etc.), driver navigation/properties, browser init/teardown, `Select(...).selectByValue/selectByVisibleText/selectByIndex/deselectAll` (inline `new Select(x).selectByX(...)` shape only), recognized `Key.*` constants → `.press(...)`, and `driver.wait(until.elementLocated/elementsLocated(...))` → a bare locator (Playwright auto-waits)
- **TODO + guidance otherwise**: `switchTo` (frame/window/alert), cookie management, `ActionChains`/`.perform()`, window handles/size, `Select` deselect variants and option enumeration, unrecognized wait conditions, an overly-configured `Builder()` chain
- **Generalized driver-reference recognition** (`driverTracking.ts`) — goes beyond a literal `this.driver`/inline-binding check to also recognize explicitly `: WebDriver`-typed variables/properties/getters, a getter named `getDriver()` by convention (matching how it's normally inherited from Selenium's own `WebElement`), static/singleton property chains (`Foo.instance.driver`), and single-level assignment provenance — this is what makes real-world Page Object Model code (not just single-script demos) actually get recognized
- **Residue detector safety net**, mirroring Python/RF's: flags any `findElement`/`findElements` call or `By.<strategy>` reference left over after every other pass, instead of letting it pass through silently
- **v1 scope note**: v1 itself (the passes above) outputs Playwright's library-mode API (`chromium.launch()`), not `@playwright/test` fixtures. See "v2: `@playwright/test` fixture lift" below for the pass that restructures onto fixtures.
- Validated against two real-world corpora (`vscode-extension-tester`, `selenium-cucumber-js`) across two rounds; less validation history than Python/RF, which have gone through several rounds each

### v2: `@playwright/test` fixture lift (`ast_engine/mochaFixtures.ts`)

Runs after v1's in-place conversion and restructures a **Mocha or Jest** suite onto `@playwright/test` fixtures — `describe` → `test.describe`, a `beforeEach`/`afterEach` hook that's *pure* browser init/teardown is deleted outright (the `page`/`browser` fixture replaces it), and `it(...)`/`test(...)` gains a `{ page }` parameter. Also drops the now-unused `playwright` launch import, unused `let driver;` declarations, and ensures `test` is imported from `@playwright/test` (merging into an existing import from that package if present). Mocha and Jest share the same relevant global names (`describe`, `it`/`test`, `beforeEach`, `afterEach`), so no framework-detection branch is needed — one name-classification table covers both. Gated on browser-init having actually fired in the file and a bare top-level `describe(...)` call existing, so it's a no-op on non-Selenium files and on Cucumber (which stays explicitly out of scope — step definitions have no per-scenario callback to wrap, a structurally different problem).

Two hook shapes are **never auto-deleted**, and are flagged with a `fixture_conversion` TODO instead of being silently skipped or guessed at:
- `before`/`beforeAll` and `after`/`afterAll` (Mocha/Jest's suite-level hooks, run once and shared across every test) — Playwright's `page` fixture is test-scoped and unavailable in `test.beforeAll`/`test.afterAll`, so a shared-driver hook has no clean fixture equivalent.
- A `beforeEach`/`afterEach` hook that mixes browser-init statements with other custom setup — deleting it would risk dropping the custom setup, so it's left as manual library-mode code with guidance to move the setup into `test.beforeEach(async ({ page }) => ...)`.

**Page Object Model correctness fix**: driver-reference receiver rewriting (`resolveDriverReceiver` in `astHelpers.ts`) now only normalizes a *bare identifier* receiver to `page` — a `this.driver`/`ClassName.driver`/`this.getDriver()` receiver keeps its original text, with just the method name rewritten. Forcing every driver-valued receiver to a bare `page` identifier (the original v1 behavior) silently broke any Page Object class reading `this.driver` from a different scope than the one that assigned it — a `ReferenceError` at runtime with no TODO or warning. This also means a `this.<property> = page;` alias inside a hook is never a candidate for the "pure browser init, delete the hook" path (deleting it would strand every downstream `this.<property>` read) — it's always left in place, routed through the mixed-hook TODO above instead.

Not yet covered: nested `describe` is expected to work (detection is per-node, not scoped to an immediate parent suite) and has a regression test, but hasn't been re-validated against the two real-world corpora above; `it.skip`/`it.only`; multiple `beforeEach` hooks in one suite; an `afterEach` hook that mixes teardown with other cleanup (no reliable signal survives to detect that case, since `convertTeardown` already deletes the teardown call statement itself regardless of what else is in the hook).
