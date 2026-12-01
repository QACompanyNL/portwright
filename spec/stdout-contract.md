# portwright stdout contract

This specifies what `portwright convert` and `portwright-js convert` print
on stdout: what was converted, and each pattern left for a person or a
coding agent to finish. A script or an agent can rely on it without reading
Portwright's source.

**Scope**: the `convert` command is the only public interface. `version`
prints a line for people, and no other command is meant for scripts.
`portwright-js` (the experimental JS/TS package) prints the same
single-file shapes, with the exceptions listed in
[JS/TS deviations](#jsts-deviations).

## Format

Every line is `key: value`, separated by the first `": "` (colon,
space) in the line. Consumers **must** split on the first occurrence only
(e.g. Python's `line.partition(": ")`, not `line.split(":")`) — a
`value` may itself contain colons (URLs, ratios, timestamps).

There is no enclosing structure (no JSON, no indentation) — the contract
is a flat sequence of lines, some of which repeat to form a group (see
`pattern` groups below).

## Success

```
status: success
input: <path>
output: <path>
conversions: <int>
unconverted: <int>
[pattern group]*
```

- `status`, `input`, `output`, `conversions`, `unconverted` — always
  present, exactly once, in this order, before any `pattern` groups.
- `input` / `output` — the paths as given or resolved on the command line,
  not necessarily absolute.
- `conversions` — the number of Selenium/SeleniumLibrary constructs the
  engine rewrote. Statistics in the migration report that are not
  conversions (such as RF's `waits_before_action`) are not included.
- `unconverted` — exactly `len(unconverted_patterns)`; always equals the
  number of `pattern` groups that follow.

### Pattern group

Repeated once per unconverted pattern, immediately after the lines
above, in the order the engine produced them (not sorted):

```
pattern: <pattern_type>
[line: <int>]*
snippet: <string>
[fix: <string>]
[docs: <url>]
```

- `pattern` — always present. See "Pattern types" below for the current
  registry; new pattern types may be added by either engine but must be
  registered there.
- `line` — zero or more, one per line number if the engine knows them.
  Absent entirely if unknown (neither engine currently populates this for
  most pattern types — treat its absence as "unknown," not "line 0" or
  "applies to the whole file").
- `snippet` — always present, single-line, `.strip()`'d. **Must not
  contain an embedded newline.** Represents the code *shape* that
  triggered the flag — sometimes the literal original source (RF's
  `unsupported_keyword`), sometimes a synthesized short descriptor (e.g.
  `"switch_to.frame()"`, `"ActionChains"`) when the real source could span
  multiple lines or otherwise not fit on one.
- `fix` — present whenever the engine has fix guidance (nearly always in
  practice, but not schema-guaranteed — check truthiness, don't assume
  presence). Distinct from `snippet`: `snippet` is "what we found," `fix`
  is "what to do about it." The two are never identical strings.
- `docs` — present only when the pattern has a documentation link.
  Currently only some Python `unsupported_pattern` entries set this;
  RF never does.

## Error

```
status: error
input: <path>
error: <string>
```

- Exactly these 3 lines, in this order, and nothing else — no
  `conversions`/`unconverted`/`pattern` lines on an error path.
- Applies to **every** failure inside `convert`: file not found,
  unsupported extension, an output folder inside the input folder, and any
  exception raised during conversion. There is exactly one error shape, and
  no failure prints nothing to stdout.
- `error` — a single-line, human-readable message. Not guaranteed stable
  across versions (don't pattern-match its text; use `status: error` as
  the signal and treat `error` as informational).

### Usage errors are a different, separate contract

Missing/malformed CLI arguments (e.g. `portwright convert` with no path)
are handled by Typer/Click before any of `portwright`'s own code runs:
usage text goes to stderr, stdout is empty, exit code is `2`. This is
Click's own contract, not this document's — an empty stdout with exit
code `2` is a usage error, not a silent failure of the `status: error`
contract (which always exits `1` and always writes to stdout).

## Folder

`portwright` only: `portwright-js` converts one file per run.

`portwright convert <folder> [<output folder>]` mirrors the folder into the
output folder (default `<folder>_playwright`): `.py`, `.robot` and
`.resource` files are converted, every other file is copied unchanged, and
hidden folders, `__pycache__`, `node_modules` and `venv` are skipped. The
input folder is the `--project-root` unless one is given.

stdout is one block per converted file, in path order, then one summary
block:

```
[file block]*
summary: folder
input: <folder>
output: <output folder>
files: <int>
failed: <int>
copied: <int>
conversions: <int>
unconverted: <int>
```

- A file block is exactly the single-file **Success** or **Error** shape
  above, its `input`/`output` naming that file. A block starts at a
  `status:` line; the summary starts at its `summary:` line. Split on those
  two keys.
- A file that fails is reported with an Error block and the run goes on;
  nothing is written for it.
- `files` — converted plus failed files (copied files are not counted);
  `failed` — the Error blocks; `copied` — files copied unchanged.
- `conversions` / `unconverted` — the sums over the Success blocks.
- An error before any file is converted (folder not found, output folder
  inside the input, output is a file) is a single Error block and no
  summary.
- Exit code `1` if any file failed, else `0`.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | `status: success` was printed (a folder: every file converted) |
| `1` | `status: error` was printed (see Error, above; a folder: at least one file failed) |
| `2` | Usage error — bad/missing CLI arguments; Click's contract, stdout empty |

## Pattern types

| `pattern_type` | Engine | `snippet` | `fix` |
|---|---|---|---|
| `unsupported_keyword` | RF | original keyword call, verbatim | specific guidance for that keyword |
| `rf_unsupported_locator` | RF | original call or definition, verbatim | a locator strategy or form with no faithful Browser selector (`jquery`, `dom`, a custom strategy, a ` >> ` chain): the call is commented out; or a value that looks like a locator but is not used only as one (variable, argument default, literal passed to a keyword): it stays as written |
| `rf_unsupported_argument` | RF | original call (or `Library` import), verbatim | names the argument that cannot be carried over; the call is commented out, not converted without it |
| `rf_selenium_residue` | RF | the flagged statement/call, verbatim | generic "convert manually" (no specific recipe — this is the catch-all) |
| `rf_strict_mode_risk` | RF | the converted call, verbatim | make the locator unique, or index it explicitly |
| `rf_element_state_depth` | RF | the converted call, verbatim | use `visible` unless the check is deliberately presence-only |
| `rf_unnecessary_sleep` | RF | the converted call, verbatim | remove, or replace with an explicit state wait |
| `rf_ajax_race` | RF | the converted call, verbatim | add an explicit visibility wait before the read |
| `rf_option_click` | RF | the converted call, verbatim | drive the parent `<select>` with `Select Options By` |
| `rf_locator_name_mismatch` | RF | the converted call, verbatim | leave the prefix alone — it is correct; rename the variable if the mismatch bothers you |
| `rf_iframe_scope` | RF | the original `Select Frame` call, verbatim | confirm the inferred frame scope matches the original intent |
| `rf_frame_text` | RF | the original `Page Should (Not) Contain` call, verbatim | SeleniumLibrary also searched frames; in a file that selects frames, check the text inside the frame if it is in one |
| `rf_manual_review` | RF | the original keyword call, verbatim | verify the converted keyword against the page (mapping marked `requires_manual_review`) |
| `unsupported_pattern` | Python | synthesized short code descriptor (e.g. `switch_to.frame()`) | specific guidance |
| `selenium_residue` | Python, JS | Python: the flagged pattern's shape or reason; JS: the flagged code | generic "convert manually" (catch-all) |
| `browser_options` | Python | the option settings removed with the browser setup, `; `-separated (or `options=<expression>` when they are built elsewhere) | Playwright takes them as `launch()` / `new_context()` arguments: add the ones the tests need |
| `select_property` | Python | `Select(...).<attr>` | specific guidance |
| `select_deselect` | Python | `Select(...).<method>(...)` | specific guidance |
| `webdriverwait_condition` | Python | `EC.<condition>(...)` | specific guidance |
| `execute_script` | Python, JS | `execute_script(...)`; JS: the `executeScript(...)` call | specific guidance |
| `element_property_receiver` | Python | `<receiver>.<property>` (e.g. `resp.text`) | converted as a Selenium element property (`.text` → `.inner_text()`, `.size`/`.location` → `.bounding_box()`) on a receiver not known to hold an element; restore the original if it is not one |
| `switch_to` | JS | the `switchTo()` call | frames, windows or alerts: the Playwright way |
| `cookie_management` | JS | the cookie call | the matching `context` cookie method |
| `key_constant` | JS | the `Key.*` reference | a `Key.*` with no known Playwright key name: write the key name |
| `wait_condition` | JS | the `until.*` condition | an element-state condition: use an `expect(locator)` assertion or `page.waitForFunction()` |
| `select_operation` | JS | the `Select` call | a deselect variant: use `selectOption`, which replaces the whole selection |
| `select_query` | JS | the `Select` call | option enumeration: read the options with a locator |
| `action_chain` | JS | the `actions()` chain | `page.mouse` / `page.keyboard`, or `hover()` / `dragTo()` on a locator |
| `window_handle` | JS | the window-handle call | use `context.pages()` instead of handles |
| `window_size` | JS | the window-size call | a context `viewport` or `page.setViewportSize()`; no maximize or minimize |
| `complex_browser_init` | JS | the `Builder()` chain | the chain configures more than the browser: carry the options over by hand |
| `fixture_conversion` | JS | the hook, verbatim | a `before`/`beforeAll`/`after`/`afterAll` hook, or one that mixes browser setup with other setup, was not moved onto `@playwright/test` fixtures |

Three families exist by design, and a consumer should treat them
differently:
- **Specific** (`unsupported_keyword`, `rf_unsupported_argument`, `rf_unsupported_locator`, `unsupported_pattern`,
  `select_property`, `select_deselect`, `webdriverwait_condition`,
  `execute_script`, `browser_options`, and every JS type except `selenium_residue`) — the engine recognizes exactly what construct this
  is and `fix` names a concrete replacement.
- **Catch-all** (`selenium_residue`, `rf_selenium_residue`) — the final
  residue-detector pass; the engine only knows "this still looks like
  Selenium," not what it should become. `fix` is generic: read the flagged
  code closely, since there is no known recipe.
- **Advisory** (`rf_strict_mode_risk`, `rf_element_state_depth`,
  `rf_unnecessary_sleep`, `rf_ajax_race`,
  `rf_option_click`, `rf_locator_name_mismatch`, `rf_iframe_scope`,
  `rf_frame_text`, `rf_manual_review`, `element_property_receiver`) — the code
  converted successfully and is valid, but
  Playwright's execution model may make it behave differently from
  Selenium. These are judgement calls that depend on the page under test,
  so the engine annotates and never rewrites. Unlike the other two
  families, an advisory may legitimately be dismissed without any edit.

  `rf_locator_name_mismatch` is the one advisory that exists to *prevent* an
  edit rather than prompt one: it marks output that is correct but reads as
  wrong, because the strategy prefix comes from the variable's value while its
  name says something else. Consumers should not treat it as outstanding work.

Adding a new `pattern_type` is not a breaking change to this contract as
long as the group shape (`pattern`/`line`*/`snippet`/`fix`?/`docs`?) is
respected — consumers must not hard-code an exhaustive list and must
treat an unrecognized `pattern_type` as "needs manual review," the same
as any other pattern.

## JS/TS deviations

`portwright-js` does not yet meet this contract in two places:

- A `snippet` can span several lines (the flagged code as written, such as a
  whole hook for `fixture_conversion`). A consumer that reads line by line
  sees the extra lines as lines without a `": "`.
- A usage error (such as `portwright-js convert` with no file) exits `1`, not
  `2`. As for `portwright`, stdout is empty.

## Non-goals

- No JSON output mode. If one is added later, it's a new, separate
  contract (e.g. `--format json`), not a replacement for this one.
- No schema/version negotiation — this document has no version field yet.
  If the shape changes in a backward-incompatible way, that will need one.
- Commands other than `convert` are out of scope (see Scope).

## Conformance

`tests/unit/test_stdout_contract.py` runs the real `portwright` CLI on both
engines and checks every rule above; `packages/js/tests/stdoutContract.test.ts`
does the same for `portwright-js`. A change to this contract updates that suite in the
same change.
