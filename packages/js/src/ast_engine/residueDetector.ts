/**
 * Residue detector — a final catch-all pass over the fully-converted tree.
 *
 * Mirrors the Python/RF engines' residue detectors (`ast_engine/visitors/
 * residue_detector_visitor.py`, `rf_engine/residue_detector.py`): rather than
 * chasing every possible unrecognized Selenium shape with a dedicated
 * conversion rule, run one last pass after every other pass has run and flag
 * the handful of unambiguous signals that a statement still references
 * Selenium — restoring the mapped-or-TODO guarantee instead of letting
 * residue pass through silently. Never attempts to convert anything.
 *
 * Closes a real invisible-residue gap found during real-codebase validation
 * (`selenium-cucumber-js` exposes locators via a lowercase `by` helper, so
 * `driver.findElement(by.css(...))` didn't match pass 2's literal `By` name
 * check and was left completely unconverted with zero TODO either): any
 * `findElement`/`findElements(...)` call still present after pass 2 has run
 * is, by definition, one pass 2 didn't recognize — regardless of *why*
 * (non-literal locator value, a custom locator helper, star-style args) — so
 * it's flagged here rather than guessed at.
 *
 * Guidance enrichment (`resolveLocatorBinding`/`findIndirectConsumerMethodNames`, found via real
 * corpus validation against a Page Object Model suite): a locator declared once as a class
 * property or variable (`this.emailField = By.id("username")`) and consumed by name elsewhere is
 * an extremely common real-world shape. This is still never converted — only the TODO *text* is
 * upgraded when a single unambiguous `By.X(literal)` assignment can be traced (mirrors RF's
 * `variable_resolver.py`: resolve by value, not spelling; ambiguous/reassigned falls back to the
 * generic message, never guessed): a `findElement(this.x)` argument that resolves gets told the
 * concrete Playwright selector instead of "non-literal locator value" boilerplate, and a
 * declaration whose only real consumers are custom helper methods (`this.type(locator, ...)`)
 * gets those methods named explicitly. Resolving what those helpers themselves do with the value
 * would need interprocedural dataflow analysis across function boundaries — a different kind of
 * problem than this structural tool solves, and deliberately not attempted.
 */

import type { ASTPath, Collection, JSCodeshift } from "jscodeshift";

import type { UnconvertedPattern } from "../reporting/models.js";
import { makeUnconvertedPattern } from "../reporting/models.js";
import { attachLeadingTodoComment, unwrapToStatement } from "./astHelpers.js";
import { convertByLocatorToPlaywrightSelector } from "./locatorMappings.js";

const BY_STRATEGY_NAMES = new Set([
  "id",
  "name",
  "className",
  "tagName",
  "css",
  "xpath",
  "linkText",
  "partialLinkText",
]);

/**
 * True for a bare `By` identifier or a namespace-aliased chain ending in
 * `.By` (e.g. `sw.By` for `const sw = require('selenium-webdriver')`) —
 * mirrors Python's `receiver_name == "By" or receiver_name.endswith(".By")`.
 */
function isByReference(node: any): boolean {
  if (!node) return false;
  if (node.type === "Identifier" && node.name === "By") return true;
  return node.type === "MemberExpression" && node.property?.type === "Identifier" && node.property.name === "By";
}

/** Identifies a `By.X(...)` call's literal strategy/value, mirroring pass 2's own extraction. */
function parseLiteralByCall(node: any): { strategy: string; value: string } | null {
  if (node?.type !== "CallExpression") return null;
  const callee = node.callee;
  if (callee?.type !== "MemberExpression" || !isByReference(callee.object) || callee.property?.type !== "Identifier") {
    return null;
  }
  if (!BY_STRATEGY_NAMES.has(callee.property.name)) return null;
  const arg = node.arguments[0];
  if (!arg || (arg.type !== "StringLiteral" && arg.type !== "Literal")) return null;
  return { strategy: callee.property.name, value: arg.value };
}

/** A name a `By.X(literal)` value is bound to: a bare variable, or a `this.<property>`. */
type LocatorBindingName = { kind: "identifier" | "property"; name: string };

/**
 * If `byCallPath` (a `By.X(...)` `CallExpression` path) is the RHS of one of the three shapes
 * pass 1-style locator declarations take in real POM code — `this.<name> = By.X(...)`,
 * `const/let <name> = By.X(...)`, or the TS class-field form `<name> = By.X(...)` — returns the
 * bound name. Purely structural (matches this file's own `isByReference`-style precedent), used
 * only to build better guidance text below — never to convert anything.
 */
function getBoundLocatorName(byCallPath: ASTPath<any>): LocatorBindingName | null {
  const parent = byCallPath.parentPath?.node as any;
  if (!parent) return null;
  if (parent.type === "AssignmentExpression" && parent.right === byCallPath.node) {
    const left = parent.left;
    if (left?.type === "MemberExpression" && left.object?.type === "ThisExpression" && left.property?.type === "Identifier") {
      return { kind: "property", name: left.property.name };
    }
    if (left?.type === "Identifier") return { kind: "identifier", name: left.name };
    return null;
  }
  if (parent.type === "VariableDeclarator" && parent.init === byCallPath.node && parent.id?.type === "Identifier") {
    return { kind: "identifier", name: parent.id.name };
  }
  if (parent.type === "ClassProperty" && parent.value === byCallPath.node && parent.key?.type === "Identifier") {
    return { kind: "property", name: parent.key.name };
  }
  return null;
}

/** Reads a bare `Identifier` or `this.<property>` `MemberExpression` reference as a binding name. */
function getReferenceBindingName(node: any): LocatorBindingName | null {
  if (node?.type === "Identifier") return { kind: "identifier", name: node.name };
  if (node?.type === "MemberExpression" && node.object?.type === "ThisExpression" && node.property?.type === "Identifier") {
    return { kind: "property", name: node.property.name };
  }
  return null;
}

function bindingMatches(node: any, binding: LocatorBindingName): boolean {
  if (binding.kind === "identifier") return node?.type === "Identifier" && node.name === binding.name;
  return (
    node?.type === "MemberExpression" &&
    node.object?.type === "ThisExpression" &&
    node.property?.type === "Identifier" &&
    node.property.name === binding.name
  );
}

/**
 * Resolves `binding` to the single `By.<strategy>('literal')` value it's assigned across the
 * whole file — mirrors RF's `variable_resolver.py` precedent (resolve by value, not spelling; an
 * unresolvable/ambiguous name is emitted bare — never guessed). Returns `null` if there isn't
 * exactly one such assignment (unassigned, reassigned, or assigned something non-literal).
 */
function resolveLocatorBinding(
  j: JSCodeshift,
  root: Collection<any>,
  binding: LocatorBindingName
): { strategy: string; value: string } | null {
  let found: { strategy: string; value: string } | null = null;
  let ambiguous = false;

  const consider = (leftNode: any, valueNode: any): void => {
    if (!bindingMatches(leftNode, binding)) return;
    const parsed = parseLiteralByCall(valueNode);
    if (!parsed) {
      ambiguous = true;
      return;
    }
    if (found) ambiguous = true;
    else found = parsed;
  };

  root.find(j.AssignmentExpression).forEach((path) => consider((path.node as any).left, (path.node as any).right));
  root.find(j.VariableDeclarator).forEach((path) => {
    const node = path.node as any;
    if (node.init) consider(node.id, node.init);
  });
  root.find(j.ClassProperty).forEach((path) => {
    const node = path.node as any;
    if (node.value) consider(node.key, node.value);
  });

  return ambiguous ? null : found;
}

/**
 * Names of methods (other than `findElement`/`findElements`, already the directly-recognized
 * case) that `binding` is ever passed into as a call *argument* anywhere in the file — the
 * "consumed via a custom helper" signal (a real, common POM shape: a locator declared once and
 * threaded through `this.type(locator, ...)`/`this.waitForVisible(locator, ...)`-style wrappers
 * rather than used directly). Resolving what those helpers do with it would need interprocedural
 * dataflow analysis across function boundaries — out of scope for this structural tool — but
 * naming them is cheap and turns a generic TODO into an actionable pointer.
 */
function findIndirectConsumerMethodNames(j: JSCodeshift, root: Collection<any>, binding: LocatorBindingName): string[] {
  const names = new Set<string>();
  root.find(j.CallExpression).forEach((path) => {
    const node = path.node as any;
    const callee = node.callee;
    const methodName = callee?.type === "MemberExpression" ? callee.property?.name : callee?.type === "Identifier" ? callee.name : null;
    if (!methodName || methodName === "findElement" || methodName === "findElements") return;
    if ((node.arguments ?? []).some((arg: any) => bindingMatches(arg, binding))) {
      names.add(methodName);
    }
  });
  return [...names].sort();
}

/** Pass 7: flags leftover Selenium references invisible to every earlier
 * pass. At most one TODO per statement — the first category to match wins,
 * so a statement matching more than one category doesn't get stacked
 * comments (mirrors Python's `_find_residue`, which stops at the first hit). */
export function detectResidue(j: JSCodeshift, root: Collection<any>): UnconvertedPattern[] {
  const unconvertedPatterns: UnconvertedPattern[] = [];
  const flaggedStatements = new Set<any>();

  // True if pass 6 (or an earlier Category A match this pass) already
  // attached a TODO to this statement — its guidance is necessarily more
  // specific than this catch-all pass's, so leave it as the only comment
  // rather than stacking a second, more generic one on top.
  function alreadyFlagged(node: any): boolean {
    return (node.comments ?? []).some((c: any) => c.leading && /TODO: \[portwright\]/.test(c.value));
  }

  function flagOnce(path: ASTPath<any>, snippet: string, suggestedFix: string): void {
    const statementPath = unwrapToStatement(j, path);
    if (flaggedStatements.has(statementPath.node) || alreadyFlagged(statementPath.node)) return;
    flaggedStatements.add(statementPath.node);

    attachLeadingTodoComment(j, statementPath.node, suggestedFix);
    const loc = (path.node as any).loc;
    unconvertedPatterns.push(
      makeUnconvertedPattern({
        patternType: "selenium_residue",
        codeSnippet: snippet,
        lineNumbers: loc ? [loc.start.line] : null,
        suggestedFix,
      })
    );
  }

  // Category A: any findElement/findElements call still in the tree after
  // pass 2 has run. A successfully-converted call is replaced wholesale by a
  // .locator(...) node, so anything still literally named findElement/
  // findElements here is, by construction, one pass 2 didn't recognize.
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const name = (path.node.callee as any).property.name as string;
      return name === "findElement" || name === "findElements";
    })
    .forEach((path) => {
      const methodName = (path.node.callee as any).property.name as string;
      const argBinding = getReferenceBindingName(path.node.arguments[0]);
      const resolved = argBinding ? resolveLocatorBinding(j, root, argBinding) : null;

      const suggestedFix = resolved
        ? `This argument resolves to By.${resolved.strategy}('${resolved.value}') (assigned via ` +
          `${argBinding!.kind === "property" ? `this.${argBinding!.name}` : argBinding!.name} = ...) — convert directly to ` +
          `page.locator('${convertByLocatorToPlaywrightSelector(resolved.strategy, resolved.value)}').`
        : `${methodName}(...) call not recognized by the automatic locator converter (e.g. a non-literal ` +
          "locator value, a custom/aliased By-like locator helper, or star-style args) — convert to " +
          "page.locator(...) manually.";

      flagOnce(path, j(path).toSource(), suggestedFix);
    });

  // Category B: a `By.<strategy>` (or namespace-aliased `X.By.<strategy>`)
  // reference used somewhere other than as the direct, inline argument of a
  // findElement/findElements call that pass 2 already converted (e.g. stored
  // in a variable, passed around as a locator object) — mirrors Python's
  // residue check for the identical shape.
  root
    .find(j.MemberExpression, { property: { type: "Identifier" } })
    .filter((path) => {
      const prop = path.node.property as any;
      return BY_STRATEGY_NAMES.has(prop.name) && isByReference(path.node.object);
    })
    .forEach((path) => {
      const refText = j(path).toSource();
      const callPath = path.parentPath;
      const binding = callPath?.node?.type === "CallExpression" && callPath.node.callee === path.node ? getBoundLocatorName(callPath) : null;
      const consumers = binding ? findIndirectConsumerMethodNames(j, root, binding) : [];

      const suggestedFix = consumers.length
        ? `${refText} is assigned to ${binding!.kind === "property" ? `this.${binding!.name}` : binding!.name}, which is only ever ` +
          `passed into custom helper method(s) ${consumers.map((n) => `${n}(...)`).join("/")} rather than used directly with ` +
          "findElement(...)/findElements(...) — portwright can't trace locator values across function boundaries. If those " +
          "helpers ultimately call driver.findElement(...)/driver.wait(until.elementLocated(...)) with this value, convert " +
          "the locator to a Playwright selector and update the helper to use page.locator(...) directly."
        : `${refText} locator reference used outside a directly-recognized findElement(...)/findElements(...) ` +
          "call — convert to a Playwright selector string manually.";

      flagOnce(path, refText, suggestedFix);
    });

  return unconvertedPatterns;
}
