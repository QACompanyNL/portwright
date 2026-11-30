# portwright stdout contract

This is the formal specification of `portwright convert`'s stdout output.
It is the interface that makes languages pluggable: any engine (Python,
Robot Framework, and eventually JS/TS) can be wired into the CLI dispatcher
and consumed by a coding agent or a script without either side reading
the other's source, as long as it emits stdout matching this document.

Backed by a golden-output conformance suite in
`tests/unit/test_stdout_contract.py` — every rule below has a corresponding
test that runs against both engines' real output, not mocked strings.

**Scope**: this document covers the `convert` command only. `version` and
`analyze-deps` have their own (currently informal, undocumented) output
shapes and are not covered here.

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
- `input` / `output` — the paths as given/resolved on the command line
  (not guaranteed absolute; whatever `Path` prints).
- `conversions` — the number of Selenium/SeleniumLibrary constructs the
  engine actually rewrote. **Not** `sum(<raw per-engine stats>.values())`
  — an engine's internal stats dict may contain non-conversion counters
  (e.g. RF's `unsupported_keywords` and `waits_before_action`), so each engine computes this value
  itself (`ConversionResult.conversions` in `pipeline/converter.py`) and
  the CLI trusts it verbatim rather than deriving it.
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
  is "what to do about it." The two must never be identical strings (see
  "Pattern types" — this was a real bug: `unsupported_pattern` used to set
  both fields to the same value).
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
- Applies uniformly to **every** failure mode inside `convert`: file not
  found, unsupported extension, an output folder inside the input folder,
  and any exception
  raised during conversion. There is exactly one error shape, produced by
  the single `_emit_error()` helper in `cli/main.py` — no failure path may
  bypass it and print nothing to stdout.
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
| `rf_redundant_wait` | RF | — | no longer emitted: a visibility wait right before an action on the same element is kept and counted in the report (`waits_before_action`) |
| `rf_ajax_race` | RF | the converted call, verbatim | add an explicit visibility wait before the read |
| `rf_option_click` | RF | the converted call, verbatim | drive the parent `<select>` with `Select Options By` |
| `rf_locator_name_mismatch` | RF | the converted call, verbatim | leave the prefix alone — it is correct; rename the variable if the mismatch bothers you |
| `rf_iframe_scope` | RF | the original `Select Frame` call, verbatim | confirm the inferred frame scope matches the original intent |
| `rf_frame_text` | RF | the original `Page Should (Not) Contain` call, verbatim | SeleniumLibrary also searched frames; in a file that selects frames, check the text inside the frame if it is in one |
| `rf_manual_review` | RF | the original keyword call, verbatim | verify the converted keyword against the page (mapping marked `requires_manual_review`) |
| `unsupported_pattern` | Python | synthesized short code descriptor (e.g. `switch_to.frame()`) | specific guidance |
| `selenium_residue` | Python | the flagged pattern's shape/reason string | generic "convert manually" (catch-all) |
| `select_property` | Python | `Select(...).<attr>` | specific guidance |
| `select_deselect` | Python | `Select(...).<method>(...)` | specific guidance |
| `webdriverwait_condition` | Python | `EC.<condition>(...)` | specific guidance |
| `execute_script` | Python | `execute_script(...)` | specific guidance |
| `element_property_receiver` | Python | `<receiver>.<property>` (e.g. `resp.text`) | converted as a Selenium element property (`.text` → `.inner_text()`, `.size`/`.location` → `.bounding_box()`) on a receiver not known to hold an element; restore the original if it is not one |

Three families exist by design, and a consumer should treat them
differently:
- **Specific** (`unsupported_keyword`, `rf_unsupported_argument`, `rf_unsupported_locator`, `unsupported_pattern`,
  `select_property`, `select_deselect`, `webdriverwait_condition`,
  `execute_script`) — the engine recognizes exactly what construct this
  is and `fix` names a concrete replacement.
- **Catch-all** (`selenium_residue`, `rf_selenium_residue`) — the final
  residue-detector pass; the engine only knows "this still looks like
  Selenium," not what it should become. `fix` is generic: read the flagged
  code closely, since there is no known recipe.
- **Advisory** (`rf_strict_mode_risk`, `rf_element_state_depth`,
  `rf_unnecessary_sleep`, `rf_redundant_wait`, `rf_ajax_race`,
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

## Non-goals (v1)

- No JSON output mode. If one is added later, it's a new, separate
  contract (e.g. `--format json`), not a replacement for this one.
- No schema/version negotiation — this document has no version field yet.
  If the shape changes in a backward-incompatible way, that will need one.
- `version` and `analyze-deps` commands are out of scope (see Scope).
