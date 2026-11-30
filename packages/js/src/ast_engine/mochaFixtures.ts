/**
 * v2, Mocha + Jest slice: lifts a `describe`/`beforeEach`/`afterEach`/`it`|`test` suite (already
 * converted to library-mode Playwright calls by the earlier passes) onto `@playwright/test`'s
 * fixture model, so `browser`/`page` no longer need manual launch/teardown at all.
 *
 * Mocha and Jest share the same relevant global names (`describe`, `it`/`test`, `beforeEach`,
 * `afterEach`) — no framework-detection branch is needed anywhere in this pass, one
 * name-classification table covers both:
 *
 *   describe('...', function () {
 *     let driver;
 *     beforeEach(async function () {
 *       driver = await new Builder().forBrowser('chrome').build();   // -> pass 1 already
 *     });                                                             //    turned this into
 *     afterEach(async function () {                                  //    browser/page/alias
 *       await driver.quit();                                         //    statements, and
 *     });                                                             //    teardown removal
 *     it('...', async function () {                                  //    already emptied
 *       await driver.get(...);  // -> already rewritten to page.goto //    afterEach.
 *     });
 *   });
 *
 * By the time this pass runs, every earlier `driver.*` call site has already been rewritten
 * to `page.*` by the driver-reference-gated passes (locators/element/driver methods) — this
 * pass only has to deal with the *structural* wiring: renaming `describe`/`it`, deleting the
 * now-redundant browser-init/teardown hooks, and threading the `page` fixture into `it`/`test`.
 *
 * `before`/`after` (Mocha) and `beforeAll`/`afterAll` (Jest) are deliberately NOT treated the
 * same as `beforeEach`/`afterEach`: they run once per suite, sharing one driver across every
 * test, and Playwright's `page` fixture is test-scoped — it isn't available in
 * `test.beforeAll`/`test.afterAll`. A hook using one of those names is never auto-deleted here,
 * even when its body would otherwise match the pure-browser-init shape — instead it's flagged
 * with a `fixture_conversion` TODO (`SUITE_LEVEL_FIXTURE_GUIDANCE`) when it shows clear evidence
 * of browser lifecycle code.
 *
 * A `beforeEach`/`afterEach` hook that mixes browser-init statements with other custom setup is
 * similarly never auto-deleted — flagged instead (`MIXED_FIXTURE_HOOK_GUIDANCE`) rather than
 * guessing which lines are safe to drop. This is also why Page Object Model code
 * (`this.driver = ...`) is effectively always left flagged rather than cleanly lifted: a
 * `this.<property> = page;` alias is deliberately excluded from `isBrowserInitStatement`'s
 * deletable shapes (see its doc comment) — `resolveDriverReceiver` (astHelpers.ts) never rewrites
 * a `this.<property>` read to bare `page`, so deleting that alias statement would strand every
 * downstream `this.<property>` reference with nothing left assigning it.
 *
 * What's explicitly out of scope for this slice (left untouched, no TODO emitted yet):
 * Cucumber and any other runner; nested `describe` blocks (expected to already work, since
 * detection is per-node not per-suite, but not yet covered by a dedicated regression test);
 * `it.skip`/`it.only`; multiple `beforeEach` hooks in one suite; a `driver` used across more than
 * the recognized launch/teardown/alias statements; an afterEach hook that mixes teardown with
 * other cleanup (no reliable post-hoc signal that it ever contained a teardown call — see
 * `isBrowserInitStatement`'s sibling check in the main pass for why).
 */

import type { ASTPath, Collection, JSCodeshift } from "jscodeshift";

import { attachLeadingTodoComment, isNameReferencedElsewhere, removeStatement, unwrapToStatement } from "./astHelpers.js";
import { PLAYWRIGHT_LAUNCH_PACKAGE, PLAYWRIGHT_TEST_PACKAGE } from "./importMappings.js";
import { MIXED_FIXTURE_HOOK_GUIDANCE, SUITE_LEVEL_FIXTURE_GUIDANCE } from "./todoMappings.js";
import type { PlaywrightBrowserType } from "./driverMethodMappings.js";
import type { UnconvertedPattern } from "../reporting/models.js";
import { makeUnconvertedPattern } from "../reporting/models.js";

interface FixtureStats {
  fixturesConverted: number;
}

// Per-test hooks: safe to delete outright when their body is pure browser-init/teardown, since
// a fresh `page` is supplied per test either way. `before`/`beforeAll`/`after`/`afterAll` are
// suite-level (run once, shared across every test) and deliberately excluded from deletion, and
// instead flagged below — see module doc.
const PER_TEST_SETUP_HOOK_NAMES = new Set(["beforeEach"]);
const PER_TEST_TEARDOWN_HOOK_NAMES = new Set(["afterEach"]);
const SUITE_LEVEL_SETUP_HOOK_NAMES = new Set(["before", "beforeAll"]);
const SUITE_LEVEL_TEARDOWN_HOOK_NAMES = new Set(["after", "afterAll"]);
const PER_TEST_CALL_NAMES = new Set(["it", "test"]);

function getHookFunctionBody(node: any): any[] | null {
  const fn = node.arguments[node.arguments.length - 1];
  if (!fn || (fn.type !== "ArrowFunctionExpression" && fn.type !== "FunctionExpression")) return null;
  if (fn.body?.type !== "BlockStatement") return null;
  return fn.body.body;
}

/**
 * True for exactly the statement shapes pass 1 (`convertBrowserInit`) generates:
 * `const browser = await <type>.launch();`, `const page = await browser.newPage();`, and the
 * trailing bare-identifier alias (`const driver = page;` or a bare `driver = page;`
 * reassignment). A hook body consisting solely of these is pure browser setup and can be deleted
 * outright — the `page` (and, if referenced, `browser`) fixture replaces it entirely.
 *
 * Deliberately does NOT match a `this.<property> = page;` alias, even though pass 1 generates
 * that shape too (the `thisPropertyName` case in `convertBrowserInit`) — `resolveDriverReceiver`
 * (astHelpers.ts) never rewrites a `this.<property>` read to a bare `page` identifier (that was
 * the POM scope-safety fix: `this.driver` may be read from a different scope than this hook), so
 * every downstream `this.<property>` reference still needs this assignment to exist. Deleting the
 * hook would strand those reads with nothing ever setting the property. A bare-identifier alias
 * has no such risk: every read of that identifier already got rewritten to `page` by the earlier
 * passes, so nothing downstream depends on the alias statement surviving.
 */
function isBrowserInitStatement(stmt: any): boolean {
  if (stmt.type === "VariableDeclaration" && stmt.declarations.length === 1) {
    const decl = stmt.declarations[0];
    if (decl.id?.type !== "Identifier") return false;
    const init = decl.init;
    if (decl.id.name === "browser" && isAwaitCall(init, null, "launch")) return true;
    if (decl.id.name === "page" && isAwaitCall(init, "browser", "newPage")) return true;
    if (init?.type === "Identifier" && init.name === "page") return true; // alias: const driver = page;
    return false;
  }
  if (stmt.type === "ExpressionStatement" && stmt.expression?.type === "AssignmentExpression") {
    const expr = stmt.expression;
    return (
      expr.operator === "=" &&
      expr.left?.type === "Identifier" &&
      expr.right?.type === "Identifier" &&
      expr.right.name === "page"
    );
  }
  return false;
}

/** Matches `await <object>.<method>()` — `object` name-checked only when `expectedObject` is given. */
function isAwaitCall(node: any, expectedObject: string | null, method: string): boolean {
  if (node?.type !== "AwaitExpression") return false;
  const call = node.argument;
  if (call?.type !== "CallExpression" || call.arguments.length !== 0) return false;
  const callee = call.callee;
  if (callee?.type !== "MemberExpression" || callee.property?.name !== method) return false;
  if (expectedObject === null) return callee.object?.type === "Identifier";
  return callee.object?.type === "Identifier" && callee.object.name === expectedObject;
}

function referencesIdentifier(j: JSCodeshift, node: any, name: string): boolean {
  return j(node).find(j.Identifier, { name }).size() > 0;
}

/**
 * Adds a `{ page }` object-pattern parameter to a hook/test callback, replacing any existing
 * params. Built by parsing real source text rather than raw AST builders — recast pretty-prints
 * a freshly `j.objectPattern()`-built node across multiple lines by default (the same quirk
 * `convertSelectDropdown` in transformer.ts works around for `ObjectExpression`).
 */
function addPageFixtureParam(j: JSCodeshift, fn: any): void {
  fn.params = [j("({ page }) => {}").find(j.ObjectPattern).get(0).node];
}

/** Attaches a TODO to the hook's enclosing statement and records an `UnconvertedPattern`. */
function flagHook(
  j: JSCodeshift,
  path: ASTPath<any>,
  guidance: string,
  unconvertedPatterns: UnconvertedPattern[]
): void {
  const statementPath = unwrapToStatement(j, path);
  attachLeadingTodoComment(j, statementPath.node, guidance);
  const loc = (path.node as any).loc;
  unconvertedPatterns.push(
    makeUnconvertedPattern({
      patternType: "fixture_conversion",
      codeSnippet: j(path).toSource(),
      lineNumbers: loc ? [loc.start.line] : null,
      suggestedFix: guidance,
    })
  );
}

export function convertMochaFixtures(
  j: JSCodeshift,
  root: Collection<any>,
  browserTypesUsed: Set<PlaywrightBrowserType>,
  stats: FixtureStats,
  unconvertedPatterns: UnconvertedPattern[]
): void {
  // Only engage once browser-init actually fired for this file, and only for files that look
  // like Mocha (a bare top-level `describe(...)` call) — everything else is left untouched.
  if (browserTypesUsed.size === 0) return;
  const describeCalls = root.find(j.CallExpression, { callee: { type: "Identifier", name: "describe" } });
  if (describeCalls.size() === 0) return;

  let converted = false;

  describeCalls.forEach((path) => {
    path.node.callee = j.memberExpression(j.identifier("test"), j.identifier("describe"));
    converted = true;
  });

  // Per-test setup hooks (beforeEach) whose body is pure browser init -> delete the whole hook.
  root
    .find(j.CallExpression, { callee: { type: "Identifier" } })
    .filter((path) => PER_TEST_SETUP_HOOK_NAMES.has((path.node.callee as any).name))
    .forEach((path) => {
      const body = getHookFunctionBody(path.node);
      if (!body || body.length === 0 || !body.every(isBrowserInitStatement)) return;
      removeEnclosingStatement(j, path);
      converted = true;
    });

  // Per-test teardown hooks (afterEach) left empty by the earlier teardown-removal pass -> delete.
  root
    .find(j.CallExpression, { callee: { type: "Identifier" } })
    .filter((path) => PER_TEST_TEARDOWN_HOOK_NAMES.has((path.node.callee as any).name))
    .forEach((path) => {
      const body = getHookFunctionBody(path.node);
      if (!body || body.length !== 0) return;
      removeEnclosingStatement(j, path);
      converted = true;
    });

  // A beforeEach hook that mixes browser-init statements with other custom setup isn't safe to
  // delete (some of those statements aren't browser-init) — flag it instead of guessing which
  // lines are safe to drop. (No equivalent afterEach check: convertTeardown already deletes the
  // teardown call statement itself regardless of what else is in the hook, so by the time this
  // pass runs there's no reliable signal left that a "mixed" afterEach ever had one.)
  root
    .find(j.CallExpression, { callee: { type: "Identifier" } })
    .filter((path) => PER_TEST_SETUP_HOOK_NAMES.has((path.node.callee as any).name))
    .forEach((path) => {
      const body = getHookFunctionBody(path.node);
      if (!body || body.length === 0) return;
      const matching = body.filter(isBrowserInitStatement).length;
      if (matching === 0 || matching === body.length) return; // pure or unrelated — handled elsewhere
      flagHook(j, path, MIXED_FIXTURE_HOOK_GUIDANCE, unconvertedPatterns);
    });

  // Suite-level hooks (before/beforeAll/after/afterAll) are never auto-deleted (see module doc)
  // — flag them when they show clear evidence of browser lifecycle code: a setup hook containing
  // a recognized browser-init statement, or a teardown hook left empty by convertTeardown.
  root
    .find(j.CallExpression, { callee: { type: "Identifier" } })
    .filter((path) => SUITE_LEVEL_SETUP_HOOK_NAMES.has((path.node.callee as any).name))
    .forEach((path) => {
      const body = getHookFunctionBody(path.node);
      if (!body || body.length === 0 || !body.some(isBrowserInitStatement)) return;
      flagHook(j, path, SUITE_LEVEL_FIXTURE_GUIDANCE, unconvertedPatterns);
    });

  root
    .find(j.CallExpression, { callee: { type: "Identifier" } })
    .filter((path) => SUITE_LEVEL_TEARDOWN_HOOK_NAMES.has((path.node.callee as any).name))
    .forEach((path) => {
      const body = getHookFunctionBody(path.node);
      if (!body || body.length !== 0) return;
      flagHook(j, path, SUITE_LEVEL_FIXTURE_GUIDANCE, unconvertedPatterns);
    });

  // `it('...', async function () { ... page ... })` -> `test('...', async ({ page }) => { ... })`
  // Jest's `test(...)` is already named `test` — same fixture-param injection, no rename needed.
  root
    .find(j.CallExpression, { callee: { type: "Identifier" } })
    .filter((path) => PER_TEST_CALL_NAMES.has((path.node.callee as any).name))
    .forEach((path) => {
      const fn = path.node.arguments[path.node.arguments.length - 1] as any;
      if (!fn || (fn.type !== "ArrowFunctionExpression" && fn.type !== "FunctionExpression")) return;
      if (fn.params.length > 0) return; // already takes params — not the plain shape this slice targets
      if (!referencesIdentifier(j, fn.body, "page")) return;

      path.node.callee = j.identifier("test");
      addPageFixtureParam(j, fn);
      converted = true;
    });

  if (!converted) return;
  stats.fixturesConverted += 1;

  // The outer `let driver;` (or similar) declaration, if the alias inside the now-deleted
  // hook was its only assignment and nothing else in the file references it any more.
  root.find(j.VariableDeclaration).forEach((path) => {
    const decl = path.node.declarations[0] as any;
    if (path.node.declarations.length !== 1 || decl.type !== "VariableDeclarator" || decl.init) return;
    if (decl.id?.type !== "Identifier") return;
    if (isNameReferencedElsewhere(j, root, path.node, decl.id.name)) return;
    j(path).remove();
  });

  reconcileImports(j, root, browserTypesUsed);
}

function removeEnclosingStatement(j: JSCodeshift, path: ASTPath<any>): void {
  removeStatement(j, unwrapToStatement(j, path));
}

/**
 * Drops the `playwright` launch import if nothing still references its named imports (the
 * removed hooks were their only use site), and ensures `test` is importable from
 * `@playwright/test` — merging into an existing import from that package if present.
 */
function reconcileImports(j: JSCodeshift, root: Collection<any>, browserTypesUsed: Set<PlaywrightBrowserType>): void {
  root.find(j.ImportDeclaration, { source: { value: PLAYWRIGHT_LAUNCH_PACKAGE } }).forEach((path) => {
    const kept = (path.node.specifiers ?? []).filter((spec: any) => {
      const localName = spec.local?.name;
      return !localName || isNameReferencedElsewhere(j, root, path.node, localName);
    });
    if (kept.length === 0) {
      j(path).remove();
    } else {
      path.node.specifiers = kept;
    }
  });

  const existingTestImport = root.find(j.ImportDeclaration, { source: { value: PLAYWRIGHT_TEST_PACKAGE } });
  if (existingTestImport.size() > 0) {
    const decl = existingTestImport.get(0).node;
    const hasTest = (decl.specifiers ?? []).some((spec: any) => spec.imported?.name === "test");
    if (!hasTest) {
      decl.specifiers = [j.importSpecifier(j.identifier("test"), j.identifier("test")), ...(decl.specifiers ?? [])];
    }
    return;
  }

  const testImport = j.importDeclaration(
    [j.importSpecifier(j.identifier("test"), j.identifier("test"))],
    j.stringLiteral(PLAYWRIGHT_TEST_PACKAGE)
  );
  root.get().node.program.body.unshift(testImport);
}
