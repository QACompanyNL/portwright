# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Setup — uv ONLY, never pip; .venv has no pip module
uv sync
source .venv/bin/activate
playwright install chromium  # required for slow/browser tests

# Run tests (coverage always collected via addopts)
pytest -q                                              # all tests
pytest -q -m "not slow"                               # skip browser-execution tests
pytest -q -m unit
pytest -q tests/unit/test_transformer*.py             # Python conversion tests
pytest -q tests/unit/test_rf_*.py                    # RF conversion tests
pytest -x -q tests/unit/test_foo.py::TestFoo::test_bar  # single test

# Quality checks (run in this order)
./.venv/bin/python -m black .
./.venv/bin/ruff check . --fix
./.venv/bin/mypy src/portwright

# CLI
portwright convert tests/                 # folder: mirrored into tests_playwright/, report inside it
portwright convert input.py output.py --verbose
portwright convert input.robot output.robot --project-root <suite folder> --report migration_report.md
portwright version
```

```bash
# JS/TS package (packages/js/) — separate npm package, not dispatched to by the Python CLI above
cd packages/js
npm install
npm run build          # tsc -p tsconfig.json; also runs automatically before `npm test` (pretest hook)
npm test                # vitest run
npm run typecheck       # tsc --noEmit
node dist/cli/main.js convert input.ts output.ts   # not published to npm — run from a local build
```

## Architecture

`portwright` is a **deterministic AST converter** — no LLM calls. The Python package converts Python Selenium tests and Robot Framework SeleniumLibrary suites to Playwright; the separate `packages/js/` npm package (see below) does the same for JS/TS `selenium-webdriver` code. The tool is designed to be driven by a coding agent that invokes `portwright convert`/`portwright-js convert` per file, parses machine-parseable `key: value` stdout, and handles residual `# TODO:` comments in the output.

### Conversion pipeline (Python package)

`pipeline/converter.py` routes by file extension (`.robot`/`.resource` → RF engine, otherwise Python AST engine). It returns a `ConversionResult(code, unconverted_patterns, ast_stats)`. This routing is Python-only — there's no unified dispatcher across `portwright`/`portwright-js` yet (see the JS/TS engine section below).

### Python AST engine (`ast_engine/`) — LibCST, 3 passes

1. **Main pass** — `import_visitor`, `call_visitor`, `attribute_visitor`, `statement_visitor` run together
2. **PropertyToMethodCall pass** — wraps driver properties that need `()` (`title`, `content`); properties tracked in `locator_mappings.py`
3. **Teardown pass** — appends cleanup statements to `tearDown`, `teardown_method`, `cleanup`, `tear_down`

Non-obvious conversion rules:
- `get_attribute("value")` → `input_value()` (special case, not generic `get_attribute`)
- Element *properties* `.text` → `.inner_text()` (rendered text, as Selenium; `text_content()` would include hidden text and may be `None`), `.size`/`.location` → `.bounding_box()`: the attribute visitor wraps them in a call (`ELEMENT_PROPERTIES_REQUIRING_CALLS`). Converted silently only on a receiver `element_tracking.py` knows holds an element (a file-wide pre-pass over the original code: assignments from `find_element(s)`/element `WebDriverWait`, list indexes, loop and comprehension variables; a name also assigned anything else is not known); any other receiver is still converted but gets an `element_property_receiver` TODO (advisory family)
- The Playwright import goes after the module docstring and any `from __future__` imports
- `driver.quit()`, `driver.implicitly_wait()`, `time.sleep()`, `switch_to.default_content()` → **removed entirely**
- `WebDriverWait(driver, N).until(EC.condition(...))` → converted directly to the locator/wait call for recognized conditions (`presence_of_element_located`, `visibility_of_element_located`, `element_to_be_clickable`, `presence_of_all_elements_located`, `visibility_of_all_elements_located`, `invisibility_of_element_located`); unrecognized conditions get a `# TODO:` and are left untouched (see `wait_condition_mappings.py`)
- `selenium.common.exceptions` names (`NoSuchElementException`, `TimeoutException`, etc.) are renamed to `TimeoutError`/`Error` everywhere they're referenced (not just the import), via `ExceptionNameVisitor.leave_Name` — the main transformer skips descending into `ImportFrom` subtrees (`visit_ImportFrom` returns `False`) so the import's own name lookup isn't corrupted by the rename
- `with webdriver.Chrome() as driver:` → the `as driver` binding is renamed to `as page` to match the body's rewritten `page.*` calls
- `Select(...).select_by_*()` / `.deselect_all()` → `.select_option(...)`; `.deselect_by_*()` and `.options`/`.all_selected_options`/`.first_selected_option` have no Playwright equivalent and get a `# TODO:`
- `Keys.*` passed to `send_keys()` → `.press("Key")` (mapping in `key_mappings.py`); plain-text `send_keys()` still → `.fill()`
- `execute_script()` → `page.evaluate()`; `switch_to.frame/window/parent_frame`, `switch_to.alert.*`, cookie methods, `execute_async_script`, `ActionChains(...).perform()`, `current_window_handle`/`window_handles`, `get_window_size`/`fullscreen_window` all get a `# TODO:` with guidance (mirrors RF's `UNSUPPORTED_KEYWORDS` guidance-note approach) rather than being silently dropped
- Browser init expands to 3 statements via `FlattenSentinel` in `statement_visitor.py`
- Selenium options (`browser_options.py`): the object (`Options()`, `webdriver.ChromeOptions()`, …) and every statement configuring it, under any name, are removed; the settings are listed in one `browser_options` TODO on the next browser setup (or on a helper's `return o`, or as a stdout-only pattern if neither exists). An `options=` expression the converter cannot see into is flagged the same way
- Quote style: if selector contains `'` wrap in `"`, otherwise `'`
- `self.driver` vs `driver` tracked via `_get_page_reference()` helper in `call_visitor`

### Robot Framework engine (`rf_engine/`) — main pass plus 3 satellite passes

- 78 mapped keywords (plus `Execute JavaScript` as written, for manual review), 103 unsupported (with guidance), 3 special (`Open Browser`, `Select Frame`, `Unselect Frame`)
- `KeywordMapping` TypedDict in `keyword_mappings.py`: `requires_manual_review` adds TODO comment; `requires_expansion` keeps a keyword out of places that hold one call (fixtures, `Run Keyword …`) — the expansions themselves are `if keyword == ...` branches in `_maybe_expand_keyword`; `new_keyword` can be a `Callable` for dynamic mapping
- **Arguments are bound first** (`arguments.py`, SeleniumLibrary 6.9.0 signatures, checked against the installed library by a test): `name=value` and positional become one form, as RF binds them. A mapping declares the arguments it `uses` (default: the required ones) and the ones it passes on as `named` (`message`, `timeout`, `error` → `message`). Any other given argument that is not its default, and a `@{list}` that may stand for several arguments, raises `CannotConvert`: the call is commented out and reported as `rf_unsupported_argument`, never converted without it. Only `loglevel` may be dropped. The same applies to `Open Browser` (URL and browser only, a browser variable read from the suite's variables; SeleniumLibrary's default is Firefox) and to `Library    SeleniumLibrary` import options (only `timeout` and a disabled `run_on_failure` carry over)
- **`docs/rf-mapping-review.md`** is the review of every mapping against SeleniumLibrary's source: each row names its paired probe case, and the differences kept on purpose are listed there (and marked `accepted:` in `tests/rf_probe/known_failures.py`). Change a mapping → update its row and its paired case
- `DOM_PROPERTIES` set in `keyword_mappings.py` controls `Get Attribute` vs `Get Property` routing
- `locator_converter.py` follows SeleniumLibrary's `ElementFinder`: one strategy table, `strategy:value` and `strategy=value` alike (first separator, caseless and spaceless); `(//` or `//` is XPath. A locator without a strategy becomes SeleniumLibrary's own default XPath (id or name; links, buttons, images, form fields also by their attributes, from the mapping's `tags`), unless `--default-prefix` is given. That flag brings back an id-only (or xpath-only) match SeleniumLibrary never does, and with it the false greens: the CLI warns on stderr when it is used, and no instructions should pass it. `link`/`partial link` match links only, case-sensitive (`a:text-is`, `a:text-matches`). `dom`, `jquery`, `sizzle`, `scLocator`, an unknown prefix (possibly a custom strategy) and any ` >> ` chain raise `LocatorNotConverted`: the call is commented out as `rf_unsupported_locator`. Kept as before: a whole-variable locator takes its strategy from the value (see below)
- **Locators written away from the call** (`locator_flow.py`): `analyze()` records, per variable and per user-keyword argument position, whether it is used as a locator (an SL locator argument, including the first argument of unsupported keywords that take one, or a locator-only argument of another user keyword: repeated to a fixed point) or as text. A definition (`*** Variables ***`, `Set … Variable`, `VAR`, `Create List/Dictionary`, `[Arguments]` default) whose value names an SL strategy is rewritten when every use is a locator use; a literal passed to a locator-only argument is rewritten at the call. Otherwise, if it names a strategy, it is left and reported as `rf_unsupported_locator` (also a locator-like literal passed to a keyword not defined in scope, or `RETURN`ed). `--project-root` analyses every file of the suite; then a value nothing reads stays as written without a TODO
- Unsupported keywords become inline `# TODO:` comments and `UnconvertedPattern` entries in stdout/report

Pass order (`convert_file`/`convert_code`): variable collection → `analyze_frame_scopes` → main transform → `RFAdvisoryDetector` → `RFResidueDetector`.

Non-obvious conversion rules:
- **Locator strategy comes from the variable's *value*, not its spelling** (`variable_resolver.py`). A bare `${ROW}` never starts with `//`, so a purely syntactic check would treat it as a plain id or name. The resolver reads `*** Variables ***` from the file *and* every imported `.resource` (via `DependencyAnalyzer`), plus single-arg `Set Variable` assignments, and follows variable-to-variable chains. Composed/indexed forms like `(${ROW})[last()]` are handled; genuinely composed selectors (`div.${CLS}`) are deliberately **not** inferred. An unresolvable variable is emitted **bare with no prefix** — never guessed, since a wrong prefix silently never matches
- A raw XPath containing a predicate (`//div[@id='x']`) used to look already-Browser-formatted because of the `=`; `_looks_like_xpath()` now excludes it from that check
- **`Select Frame`/`Unselect Frame` are consumed, not dropped** (`frame_scope.py`). Browser library selectors do *not* pierce iframes — the frame becomes a `>>>` prefix on every locator in scope, composing left-to-right for nested frames, resetting at each test-case/keyword boundary. This runs as a separate document-order pre-pass because the main transformer is bottom-up (`generic_visit` before the body loop), so it visits an `IF`/`FOR` body *before* the statements preceding it
- Wait keywords: `error` → `message=`; a bare numeric timeout gains an `s` (`normalize_timeout`)
- **One route for every call** (`visit_KeywordCall`): bodies of every block, fixtures, and calls held by `Run Keyword …` / `Run Keywords` (`nested_calls.py`, by position, as BuiltIn does). `keyword_names.py` is the only place that decides which SeleniumLibrary keyword a name means (case, spaces, underscores, import alias, suite keywords first). A nested call that cannot stay one call is kept and flagged. The residue detector goes by call (`mark_processed`), not by name.
- `Press Keys` follows SeleniumLibrary: each argument is one press, Selenium key names (plus `CTRL`, `ESC`) are held, other text is typed one character at a time; a letter with a modifier becomes a key code (`Control+KeyA`), since Playwright types "a" for `Shift+a`. With a `None` locator the one press becomes `Keyboard Key    press    <key>`; several are left open. `is_none_locator()` keeps the `None` sentinel from becoming `id=None`
- A visibility wait right before an action on the same element is kept and only counted (`waits_before_action` in the report, not a conversion): it is harmless, and parity counts it as a check. A fixed `Sleep` is flagged wherever it is written: `BuiltIn.Sleep`, inside `Run Keyword …`, in setups and teardowns; `Wait Until Keyword Succeeds` is a retry, not a sleep
- `Press Keys` on an element: `Click`, then one `Keyboard Key    press` per key on the focus, as SeleniumLibrary clicks and then sends keys to the active element (Browser's `Press Keys` re-targets the element; a slider took it differently)
- `advisory_detector.py` is annotation-only — it flags valid-but-behaviourally-different code (strict-mode risk, AJAX races, `attached` vs `visible`, `Sleep`, clicking an `<option>`) and never rewrites. Its pattern types form the third family in `spec/stdout-contract.md`. The seventh check, `rf_locator_name_mismatch`, inverts the usual intent: it fires on **correct** output that reads as wrong (`xpath=${CSS_BUTTON}` — prefix from the value, name left over from the Selenium suite) to stop a reviewer "fixing" it into a locator that never matches. Its name-side match is deliberately limited to `xpath`/`css`; `id`/`name`/`class`/`link` are ordinary words in RF variable names and would swamp it with false positives

### JS/TS engine (`packages/js/src/ast_engine/`) — jscodeshift, single-pass function pipeline

Separate npm package (`portwright-js`), not part of the Python CLI's dispatch (no unified CLI exists yet). Parses with `jscodeshift.withParser("ts")` (babel AST under the hood, not `@typescript-eslint/parser`). `transformer.ts`'s `transform()` runs a fixed sequence of passes over one `Collection` root, each a plain function (no visitor classes):

1. `convertBrowserInit` — `new Builder().forBrowser(x).build()` → `chromium.launch()` + `browser.newPage()` (3 statements, library-mode `playwright` API — **not** `@playwright/test` fixtures; that structural rewrite is v2, a separate milestone)
   `convertTeardown` — `driver.quit()`/`.close()` removed entirely (runs right after pass 1, unnumbered in the source)
2. `convertLocators` — `By.<strategy>('literal')` inside `findElement`/`findElements` → `page.locator(...)`/`.locator(...).all()`
2b. `convertExplicitWaits` — `driver.wait(until.elementLocated/elementsLocated(By.X(v)), timeout)` → a bare Playwright locator (auto-waits); other `until.*` conditions (visibility/clickability/staleness — element-based, not locator-based, no single-expression JS equivalent) fall through to a `wait_condition` TODO
3. `convertElementMethods` — WebElement methods → Locator methods (`sendKeys`→`fill`, `getAttribute("value")`→`inputValue()`, etc.); **not receiver-gated** (mirrors Python's own looseness here)
3b. `convertSelectDropdown` — `new Select(locator).selectByValue/selectByVisibleText/selectByIndex(v)`/`.deselectAll()` → `locator.selectOption(...)`; only the inline `new Select(x).selectByX(...)` shape (no two-statement Select-binding tracking, matching Python's own accepted scope limit for this feature)
4. `convertDriverMethods` — WebDriver methods → Page methods
5. `convertImports` — drops now-unreferenced `selenium-webdriver` specifiers, adds the `playwright` launcher import
6. `annotateUnconvertedPatterns` — TODO-only categories with no real conversion: `switch_to`, `cookie_management`, `key_constant` (unrecognized `Key.*`), `wait_condition`, `execute_script`, `select_operation`/`select_query` (deselect variants, option enumeration), `action_chain`, `window_handle`, `window_size`, `complex_browser_init` (a `Builder()` chain configuring more than just browser type)
7. `detectResidue` (`residueDetector.ts`) — final catch-all, mirrors the Python/RF residue detectors exactly (flag, never convert): any `findElement`/`findElements` call still literally present after pass 2 (non-literal locator, a custom/aliased `by`-like helper, star-args), or a `By.<strategy>` reference used outside a directly-recognized inline call. One TODO per statement — defers to a more specific pass-6 category already present rather than stacking comments. Guidance text enrichment (`resolveLocatorBinding`, found via real POM-corpus validation): a locator bound once to `this.<property>`/a variable via a single unambiguous `By.X(literal)` assignment gets its TODO upgraded — a `findElement(this.x)` argument names the resolved Playwright selector, a declaration whose only consumers are custom helper methods names those methods — still never auto-converted, and falls back to the generic message on any ambiguity (reassigned, non-literal) or when the locator is only ever used through other custom methods portwright can't trace into (interprocedural dataflow across function boundaries, out of scope).
   `convertMochaFixtures` (`mochaFixtures.ts`) — runs right after pass 5 (unnumbered, like pass 1's teardown sibling). v2, Mocha + Jest (one name-classification table covers both — no framework-detection branch needed): lifts a `describe`/`beforeEach`/`afterEach`/`it`|`test` suite onto `@playwright/test` fixtures. Gated on browser-init having fired **and** a bare top-level `describe(...)` call existing — a no-op otherwise, so it never touches Cucumber/non-Selenium files. Only deletes a `beforeEach` hook whose body is *exactly* the statements pass 1 generates (`isBrowserInitStatement`) — one that mixes in other setup, or a `before`/`beforeAll`/`after`/`afterAll` hook (suite-level, shared driver, no `page`-fixture equivalent — Playwright's `page` is test-scoped), is flagged with a `fixture_conversion` TODO instead of being silently skipped or deleted. Same deletion rule for `afterEach`: only removed if teardown-removal already left it empty. `it(...)`/`test(...)` gains a `{ page }` param only when its body actually references `page`. See README's "v2: `@playwright/test` fixture lift" section for the full scope boundary, including the POM receiver-rewrite fix below.

Driver-reference recognition (`isDriverReference` in `astHelpers.ts`, gates passes 2's receiver-rename, 2b, 3b's negative case, 4, 6's `wait_condition`/`execute_script`, and teardown) is built from `driverTracking.ts`'s `DriverTrackingContext` — deliberately flat/file-wide, no per-class scoping, no import-source verification (matching this file's existing `By`/`Select`/`Key` structural-only matching):
- explicit `: WebDriver`/`Promise<WebDriver>` type annotations on vars/params/class-properties/getters (`ClassProperty` and getter `ClassMethod` are distinct AST shapes, both scanned)
- a **hardcoded seeded default `"getDriver"`** in the trusted driver-returning-method set — `getDriver()` is normally inherited from Selenium's own `WebElement` base class and is essentially never redeclared locally with its own return-type annotation, so a purely annotation-driven scan would catch almost none of the real call sites
- a receiver-agnostic property check (any `MemberExpression` whose property name is tracked, not just `this.<name>`) — this one rule covers `this.driver`, `ClassName.driver`, and a nested chain like `Singleton.instance.driver` with no chained resolution needed
- single-level assignment provenance (`const x = <driver-expr>` and bare `x = <driver-expr>` reassignment) — not fixed-point/multi-hop
- `isDriverReference` unwraps one level of `await` before checking, so `await this.getDriverAsync()` (an async, `Promise<WebDriver>`-returning getter) is recognized as a receiver too

Once a receiver is confirmed driver-valued, `resolveDriverReceiver` (`astHelpers.ts`) decides what to
splice in — **only a bare `Identifier` is normalized to a literal `page`**; every other shape
(`this.driver`, `ClassName.driver`, `this.getDriver()`, an `await`-wrapped getter call, ...) keeps its
original receiver text, with just the method/property name rewritten. This was a real bug fix, not
the original design: forcing every receiver to bare `page` broke Page Object Model code where a
method reads `this.driver` from a *different* class/scope than the one whose hook assigned it —
`page` isn't in scope there, producing a silent `ReferenceError` at runtime. A bare identifier is
still safe to normalize because pass 1 (`convertBrowserInit`) always declares a `const <name> = page;`
alias in that exact lexical scope.

`removeStatement` (`astHelpers.ts`, used by `convertTeardown` and `convertMochaFixtures`'s hook
deletion) replaces a bare `j(path).remove()` for any statement found via `unwrapToStatement()` on a
driver call. Found via real-world corpus validation: `if (driver) await driver.quit();` puts the
removed statement in `IfStatement.consequent` — a single required field, not an array slot — and
jscodeshift/ast-types' generic `prune()` there falls back to preserving the `if`'s test expression
as a bare statement (`driver;`, confusing dead code, no TODO). `removeStatement` special-cases an
`if` with no `alternate`: it removes the whole `IfStatement` instead. Identifying the shape requires
comparing node identity (`ifNode.consequent === statementPath.node`) — `statementPath.parentPath.name`
does **not** read `"consequent"` here (ast-types skips that field-wrapper for a non-array child),
confirmed empirically.

Non-obvious conversion rules:
- Output target for v1 is Playwright's **library-mode** API (`chromium.launch()`), not `@playwright/test` fixtures — the browser-init TODO comment says so explicitly; don't assume `{ page }` test fixtures appear anywhere in v1 output
- Quote style: same "prefer single unless the value contains `'`" rule as Python, implemented via `parseLiteral`/`quoteSelector` in `astHelpers.ts` — a freshly-`j.stringLiteral()`-built node does **not** honor a manually-set quote character (verified empirically), so selector/option-object literals are spliced in by parsing real source text instead
- A fresh `ObjectExpression` built via raw AST builders (`j.objectExpression([j.objectProperty(...)])`) pretty-prints across multiple lines by default even for one property — `convertSelectDropdown` avoids this the same way, by parsing source text rather than building nodes
- `WebElement` method conversion (pass 3) is intentionally not gated on receiver identity at all — same looseness Python accepts for element methods

### Machine-parseable stdout

Every `convert` run prints `key: value` lines: `status`, `input`, `output`, `conversions`, `unconverted`, and per-pattern `pattern`/`line`/`snippet`/`fix` groups. A folder run prints one such block per converted file (an error block for a file that failed, and the run goes on), then a `summary: folder` block; it converts `.py`/`.robot`/`.resource`, copies other files, skips hidden folders, `__pycache__`, `node_modules` and `venv`, uses the input folder as `--project-root`, and builds one `ConversionPipeline` for every file. Spec: `spec/stdout-contract.md`.

## Key constraints

- **`uv` only** — build backend is hatchling; version sourced from `src/portwright/__init__.py`
- **Python: 3.11 minimum, develop on 3.15** (`.python-version`). Supported = every CPython still receiving security fixes; CI tests 3.11–3.15 (browser tests on the oldest and newest). Raise the minimum when 3.11 reaches end of life (October 2027), not before: the code needs nothing newer, and enterprise suites lag
- **`tests/fixtures/` is excluded from pytest discovery** — it holds input/expected file pairs, not test modules (`norecursedirs` in `pyproject.toml`)
- **`--strict-markers` enforced** — using an undefined marker (`unit`, `integration`, `slow`) causes an error
- **Mypy strict for `src/`** — `disallow_untyped_defs=true`; relaxed for `tests/`
- **Modern typing only** — `list[int]`, `str | None`; never `List`, `Optional`
- Default output path when no arg given: `{stem}_playwright{ext}` for a file, `{folder}_playwright` for a folder (which must not be inside the input)
- **JS/TS is experimental** (README says so, with its known unflagged gaps): keep it labelled until those are fixed
- **`packages/js/` is fully independent** — its own `package.json`/`tsconfig.json`/vitest config, not covered by any of the Python commands above, not dispatched to by the Python CLI, not published to npm (build from source: `cd packages/js && npm install && npm run build`)
