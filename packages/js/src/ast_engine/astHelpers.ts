import type { ASTPath, Collection, JSCodeshift } from "jscodeshift";
import type { DriverTrackingContext } from "./driverTracking.js";

/** True when `path`'s call/expression is the direct argument of an `await`. */
export function isAwaitWrapped(path: ASTPath): boolean {
  const parent = path.parentPath?.node;
  return parent?.type === "AwaitExpression";
}

/** Walks up from `path` to the enclosing statement — where a TODO comment attaches. */
export function unwrapToStatement(j: JSCodeshift, path: ASTPath): ASTPath<any> {
  const statementPaths = j(path).closest(j.Statement).paths();
  return statementPaths[0] ?? path;
}

/**
 * Removes `statementPath` from its enclosing tree. Prefer this over a bare `j(path).remove()`
 * for anything found via `unwrapToStatement()` on a driver/teardown call — a plain `.remove()`
 * assumes the statement lives in an array (a block's `body`), which isn't true for an un-braced
 * single-statement `if`/`for`/`while` body (e.g. `if (driver) await driver.quit();`, a real shape
 * found via real-world corpus validation). There, the statement is the sole value of a required
 * non-array field (`IfStatement.consequent`), and jscodeshift/ast-types' generic `prune()` falls
 * back to preserving the `if`'s test expression as a bare statement in case it has side effects
 * (`driver;` — dead, confusing code, silently left with no TODO since nothing downstream expects
 * this shape). When the statement being removed is the sole consequent of an `if` with no
 * `alternate`, the whole `IfStatement` is removed instead — safe here because the guard's only
 * purpose was gating the now-removed statement, and a bare identifier/property-access test
 * expression (`driver`, `this.driver`, ...) has no side effects worth preserving.
 */
export function removeStatement(j: JSCodeshift, statementPath: ASTPath<any>): void {
  // ast-types' `.parentPath` skips the intermediate `consequent`/`alternate` field wrapper for a
  // non-array child, landing directly on the nearest actual NodePath ancestor — so identifying
  // this shape has to compare node identity (`ifNode.consequent === statementPath.node`), not
  // `parentPath.name` (which reads as the *grandparent's* array index/field name here, not
  // "consequent", confirmed empirically).
  const ifNode = statementPath.parentPath?.node;
  if (ifNode?.type === "IfStatement" && ifNode.consequent === statementPath.node && !ifNode.alternate) {
    j(statementPath.parentPath).remove();
    return;
  }
  j(statementPath).remove();
}

/**
 * True when `node` refers to a known Selenium WebDriver-valued expression:
 * a name in `ctx.names` (assigned by browser-init tracking, explicit
 * `: WebDriver` type annotations, or provenance propagation — see
 * `driverTracking.ts`); a `<any-receiver>.<name>` member access where `name`
 * is a tracked WebDriver-typed property (deliberately not restricted to
 * `this`/a bare identifier receiver — this is what makes `this.driver`,
 * `ClassName.driver`, and a nested chain like `VSBrowser.instance.driver` all
 * recognized by one rule, with no chained resolution needed: we only need
 * the *property name* to be proven WebDriver-typed, not the receiver); or a
 * zero-arg call to a tracked driver-returning method (`this.getDriver()`,
 * unwrapping one level of `await` so `await this.getDriverAsync()` — the
 * only way an async, `Promise<WebDriver>`-returning getter is ever actually
 * used as a receiver — is recognized too).
 */
export function isDriverReference(node: any, ctx: DriverTrackingContext): boolean {
  if (!node) return false;
  if (node.type === "AwaitExpression") return isDriverReference(node.argument, ctx);
  if (node.type === "Identifier" && ctx.names.has(node.name)) return true;
  if (node.type === "MemberExpression" && node.property?.type === "Identifier" && ctx.typedProperties.has(node.property.name)) {
    return true;
  }
  if (
    node.type === "CallExpression" &&
    node.arguments.length === 0 &&
    node.callee?.type === "MemberExpression" &&
    node.callee.property?.type === "Identifier" &&
    ctx.returningMethods.has(node.callee.property.name)
  ) {
    return true;
  }
  return false;
}

/**
 * Resolves the receiver to splice in for a call already confirmed driver-valued via
 * `isDriverReference()`. A bare identifier (`driver`, `myDriver`, an aliased local var, ...) is
 * safe to normalize to a literal `page` — pass 1 (`convertBrowserInit`) guarantees a
 * `const <name> = page;` alias in that exact lexical scope. Anything else — `this.driver`,
 * `ClassName.driver`, `this.getDriver()`, an `await`-wrapped form, ... — is NOT guaranteed to be
 * read from that same scope. The dominant real-world case: a Page Object Model method reading
 * `this.driver` from a *different* class than the one whose hook assigned it. Forcing that
 * receiver to a bare `page` identifier produced a silent `ReferenceError` at runtime (verified
 * empirically against a POM fixture) — the original receiver expression already evaluates to the
 * page object once pass 1's `this.<property> = page` assignment has run, so it's kept exactly as
 * written and only the accessed method/property name changes at the call site.
 */
export function resolveDriverReceiver(j: JSCodeshift, node: any): any {
  return node?.type === "Identifier" ? j.identifier("page") : node;
}

/**
 * Attaches a `// TODO: [portwright] ...` leading comment directly to a statement
 * node. Takes a raw node (not an `ASTPath`) so it works uniformly on both
 * in-tree statements (pass `path.node`) and freshly-parsed snippet nodes that
 * aren't wrapped in a path within the main tree (e.g. the browser-init pass's
 * generated `page` statement) — verified via a live probe that direct
 * `.comments` assignment on a freshly-parsed node prints correctly.
 */
export function attachLeadingTodoComment(j: JSCodeshift, node: any, commentText: string): void {
  const comment = j.commentLine(` TODO: [portwright] ${commentText}`, true, false);
  node.comments = node.comments ? [comment, ...node.comments] : [comment];
}

/**
 * Ported from Python's `_quote_selector`: prefer single quotes, switch to
 * double quotes only when the value itself contains a literal `'`.
 * Returns the FULL quoted source text (including the quote characters),
 * ready to pass to `parseLiteral()`.
 */
export function quoteSelector(value: string): string {
  if (value.includes("'")) {
    return `"${value.replace(/"/g, '\\"')}"`;
  }
  return `'${value}'`;
}

/**
 * Parses a tiny standalone snippet containing a literal with the exact
 * desired quote character and returns the resulting expression node.
 *
 * jscodeshift/recast does NOT honor a manually-set `.extra.raw` for quote
 * control on newly-built string literals (verified empirically — it falls
 * back to double quotes regardless). Parsing real source text and splicing
 * the resulting node in is the technique that actually preserves the
 * requested quote character, confirmed against both untouched sibling code
 * and freshly-built surrounding call structure.
 *
 * `quotedSourceText` must already include its own quote characters, e.g.
 * `"'#username'"` or `"\"has'apostrophe\""` — use `quoteSelector()` to build it.
 *
 * Wrapping as `const _t = ...` (rather than a bare statement) avoids the
 * directive-prologue ambiguity a lone top-level string-literal statement
 * hits in JS/TS parsers (treated like `"use strict"`, not a plain expression).
 */
export function parseLiteral(j: JSCodeshift, quotedSourceText: string): any {
  const tiny = j(`const _t = ${quotedSourceText};\n`);
  return tiny.find(j.VariableDeclarator).get(0).node.init;
}

/**
 * True when some occurrence of Identifier `name` exists outside `excludeNode`'s own subtree.
 * Used to check whether a binding (an import specifier, a `let driver;` declarator, ...) is
 * still needed before dropping it — a later pass can leave a reference to `name` behind even
 * after the statement that introduced it is gone.
 */
export function isNameReferencedElsewhere(j: JSCodeshift, root: Collection<any>, excludeNode: any, name: string): boolean {
  let found = false;
  root.find(j.Identifier, { name }).forEach((idPath) => {
    if (found || idPath.node === excludeNode) return;
    let ancestor: ASTPath<any> | null = idPath.parentPath;
    while (ancestor) {
      if (ancestor.node === excludeNode) return;
      ancestor = ancestor.parentPath;
    }
    found = true;
  });
  return found;
}
