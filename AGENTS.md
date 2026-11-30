# Portwright - Agent Instructions

**Project**: Selenium to Playwright migration tool for Python AND Robot Framework

## Quick Start

```bash
# Setup — uv ONLY, never pip
uv sync
source .venv/bin/activate
playwright install chromium  # Required for slow/browser tests

# Run tests
pytest -q                        # All (coverage always runs via addopts)
pytest -q -m "not slow"          # Skip browser-execution tests
pytest -q -m unit
pytest -q tests/unit/test_transformer*.py   # Python conversion tests
pytest -q tests/unit/test_rf_*.py          # RF conversion tests
pytest -x -q tests/unit/test_foo.py::test_bar  # Single test

# Quality checks (run in this order)
./.venv/bin/python -m black .
./.venv/bin/ruff check . --fix
./.venv/bin/mypy src/portwright

# CLI
portwright convert tests/                 # whole folder → tests_playwright/
portwright convert input.py output.py --verbose
portwright convert input.robot output.robot --report migration_report.md
portwright version
```

## Dependency Management

- **`uv` only** — `.venv` has no `pip` module; `python -m pip` will fail
- Dev deps in `[tool.uv]` → `dev-dependencies` in `pyproject.toml`
- Build backend: **hatchling** (not setuptools); version sourced from `src/portwright/__init__.py`
- No CI, no pre-commit hooks configured

## Test Markers (`--strict-markers` enforced)

- `unit` — fast unit tests
- `integration` — E2E conversion tests
- `slow` — runs actual Playwright browser; requires `playwright install chromium`

### Pytest Quirks

- Coverage always collected (`addopts` includes `--cov=portwright`)
- `tests/fixtures/` is **excluded from discovery** — they are input/expected file pairs, not test modules
- `--strict-markers` and `--strict-config` both enabled; using an undefined marker causes an error

## Project Structure

```
src/portwright/
├── cli/main.py              # Typer entrypoint; machine-parseable stdout
├── ast_engine/              # Python: LibCST-based, 3-pass
│   ├── transformer.py       # Orchestrates 3 passes
│   ├── import_mappings.py   # Import conversion rules; SELENIUM_EXCEPTION_MAPPINGS
│   ├── locator_mappings.py  # DOM_PROPERTIES dict — drives property vs method routing
│   ├── cleanup_mappings.py  # Statement removal patterns
│   ├── key_mappings.py      # Selenium Keys.* → Playwright key name mappings
│   ├── wait_condition_mappings.py  # expected_conditions function → locator/wait conversion type
│   └── visitors/            # import, call, attribute, statement, property_call, teardown, exception_name, residue_detector
├── rf_engine/               # RF: single-pass AST keyword mapping + locator conversion
│   ├── transformer.py       # RF AST transformer
│   ├── keyword_mappings.py  # ~885 lines; KeywordMapping TypedDict; DOM_PROPERTIES at line 36
│   ├── locator_converter.py # 9 locator strategies (~91% coverage)
│   ├── dependency_analyzer.py  # RF file dependency graph builder
│   ├── prefix_utils.py      # Shared library-prefix stripping (used by transformer + residue_detector)
│   ├── residue_detector.py  # Final catch-all pass: flags SL keywords no other pass caught
│   └── unsupported.py
├── pipeline/                # converter.py — deterministic conversion of one file's code
├── reporting/
│   ├── models.py            # UnconvertedPattern dataclass
│   └── report_writer.py     # Append-only markdown report generation
└── utils/                   # (empty placeholder package)
tests/
├── unit/
├── fixtures/                # Input/expected output pairs — NOT test files
└── output/                  # Integration test artifacts (contains nested .venv)
```

## Architecture

### Design Philosophy

`portwright` is a **deterministic converter** (per file or per folder), not an end-to-end migration orchestrator. The agent (OpenCode, Claude Code, Copilot, etc.) drives the workflow by:

1. **Analyzing** the project to find Selenium files
2. **Invoking** `portwright convert` per file
3. **Parsing** machine-parseable stdout lines
4. **Reviewing** inline `# TODO:` comments and the append-only `migration_report.md`

The tool never calls LLMs. It produces machine-parseable stdout so the agent can decide what to do next.

### Python AST (LibCST, 3 passes)

1. Main: imports, calls, attributes, statements
2. `PropertyToMethodCall`: `page.title` → `page.title()`; `page.url` stays (tracked in `locator_mappings.py`)
3. `Teardown`: detects `tearDown`, `teardown_method`, `cleanup`, `tear_down`; appends cleanup without removing user code

Key non-obvious conversions:
- `get_attribute("value")` → `input_value()` (special case, not generic get_attribute)
- `.text` → `.inner_text()`, `.size`/`.location` → `.bounding_box()` (wrapped in a call; silent only on receivers `element_tracking.py` knows hold an element, otherwise flagged `element_property_receiver`)
- `driver.quit()` → **removed** (not converted)
- `driver.implicitly_wait()` → **removed**
- `time.sleep()` → **removed** (Playwright auto-waits)
- `switch_to.default_content()` → **removed**
- `WebDriverWait(driver, N).until(EC.condition(...))` → recognized conditions (presence/visibility/clickable/all-elements/invisibility) convert directly to `page.locator(...)` / `.wait_for(state=...)`, since Playwright auto-waits; unrecognized conditions get `# TODO:` and are left as literal Selenium code (see `wait_condition_mappings.py`)
- `selenium.common.exceptions` names → renamed everywhere (not just the import) to `TimeoutError`/`Error` via `ExceptionNameVisitor`; the main transformer's `visit_ImportFrom` returns `False` so this rename never touches the import statement's own name lookup
- `with webdriver.Chrome() as driver:` → `as driver` renamed to `as page` to match the body's rewritten calls
- Every other previously-silent gap (switch_to frame/window/alert, cookies, ActionChains, execute_async_script, window handles/size, Select deselect variants) now gets a `# TODO:` with guidance instead of being silently dropped — mirrors RF's `UNSUPPORTED_KEYWORDS` approach
- Browser init expands to 3 statements via `FlattenSentinel` in `statement_visitor.py`
- Quote style: if selector contains `'` → wrap in `"`, otherwise `'`
- `self.driver` vs `driver` tracked via `_get_page_reference()` / `_page_ref_for_driver_expr()` helpers
- `ResidueDetectorVisitor` runs as a final read-mostly pass after the 3 main passes: flags star-unpacked `find_element(*locator)`, plain `import selenium...` statements, and (aliased) `By.` attribute chains that survived every other pass untouched — annotation only, never converts. `ImportVisitor` only deletes an `ImportFrom` when the submodule is a *known* removable entry in `IMPORT_MAPPINGS` (`is_mapped_selenium_module()`); an unmapped submodule is left in place for this pass to flag, instead of being silently deleted while its usages (e.g. `by.By.X` from `from selenium.webdriver.common import by`) go dangling

### Robot Framework (single pass + fixture conversion + residue detector)

- 59 mapped keywords, 123 unsupported (with guidance), 1 special (`Open Browser`)
- `KeywordMapping` TypedDict flags: `requires_manual_review` (adds TODO comment), `requires_expansion` (one → many keywords), `new_keyword` can be a `Callable` for dynamic mapping
- `DOM_PROPERTIES` set at `keyword_mappings.py:36` controls `Get Attribute` vs `Get Property` routing
- Unsupported keywords become inline `# TODO:` comments + `UnconvertedPattern` entries in stdout/report
- `[Setup]`/`[Teardown]` and the settings-table `Suite/Test Setup/Teardown` are fully converted (name, locator, `transform_args`) via `_convert_fixture_keyword` — not just a name swap. Left flag-only (not converted): unsupported keywords in a fixture (removing the statement could silently drop cleanup across the suite) and `Open Browser` as a fixture (needs 2 keywords, a fixture holds 1). `[Template]`/`TestTemplate` is always flagged, never converted — its arguments live in the test body's data rows, not the statement itself
- `RFResidueDetector` (`residue_detector.py`) runs as a second full-tree pass after the main transformer: flags a known SL keyword name buried in a BuiltIn meta-keyword's arguments (`Run Keyword And Expect Error`, `Wait Until Keyword Succeeds`, ...; only literal-prefixed nested keywords get auto-recognized there), a case-mismatched call, or a custom library import alias (captured from `visit_LibraryImport` before it's renamed to `Browser`)

## CLI & Machine-Parseable Output

### Commands

- `convert <input> [output] [--report PATH] [--project-root DIR] [--verbose]` — convert a file, or mirror a folder (convert `.py`/`.robot`/`.resource`, copy the rest)
- `version` — show version string

### Stdout Format (machine-parseable)

Every `convert` invocation prints `key: value` lines to stdout — agents parse these directly; no `AGENT_INSTRUCTIONS.md` is generated.

**`spec/stdout-contract.md` is the single source of truth** for this format (exact field order, success/error shapes, exit codes, the full `pattern_type` registry, parsing rules like "split on first `': '` only"), backed by a golden-output conformance suite (`tests/unit/test_stdout_contract.py`) run against real CLI output from both engines. Update the spec *and* that suite together if the contract ever changes — don't just edit one.

### Inline Comments

Unconverted patterns are also written as inline `# TODO:` comments in the converted file, with verbose explanations and example fixes. This gives the human editor immediate context.

### Migration Report

`--report PATH` (default: `migration_report.md` in cwd for a file, in the output folder for a folder) is an **append-only** markdown file. Each `convert` invocation appends a per-file section. It is for human reference; agents use stdout.

## Code Style

- Black: line-length 88, target py311
- Ruff: select E,W,F,I,B,C4,UP; ignore E501; `tests/` also ignores PLR2004,S101,TID252
- Mypy: `disallow_untyped_defs=true` for `src/`; false for `tests/`
- Modern typing only: `list[int]`, `str | None` — never `List`, `Optional`

## CLI Output Defaults

- Single file, no output arg: `{stem}_playwright{ext}`
- Folder, no output arg: `{folder}_playwright` (must not be inside the input)

## References

- `pyproject.toml` — authoritative config for all tools
