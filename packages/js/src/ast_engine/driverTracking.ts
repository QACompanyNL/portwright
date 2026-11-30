/**
 * Generalized WebDriver-reference recognition for the JS/TS engine.
 *
 * `isDriverReference()` (astHelpers.ts) originally only recognized the literal
 * binding name produced by an inline `new Builder().forBrowser(x).build()`
 * chain, plus a hardcoded `this.driver` check. Real-codebase validation found
 * this misses the dominant real-world shape in Page Object Model Selenium/TS
 * code: driver access via a getter method (`this.getDriver()`), a
 * differently-named injected class property (`this._driver`), a static or
 * nested singleton property chain (`VSBrowser.instance.driver`), or a
 * variable assigned from any of these.
 *
 * This module collects three kinds of static (syntactic, not type-checker)
 * signal from a file and feeds them into a shared `DriverTrackingContext`:
 * explicitly `: WebDriver`-typed bindings, `: WebDriver`-typed
 * properties/getters (checked by property name only, any receiver shape —
 * see `isDriverReference`), and `: WebDriver`-returning methods (seeded with
 * the real-world `getDriver` convention by bare-name trust, since that name
 * is normally inherited from Selenium's own `WebElement` base class and is
 * never redeclared locally with its own return-type annotation — an
 * annotation-only scan would recognize almost none of the real call sites).
 *
 * Deliberately flat and file-wide (no per-class scoping) and deliberately no
 * `selenium-webdriver` import-source verification for the `WebDriver` name —
 * both match this file's existing precedent (`By`/`Select`/`Key` are already
 * matched purely structurally elsewhere in this engine, and the original
 * `knownDriverNames` was already a flat, unscoped, per-file set).
 */

import type { Collection, JSCodeshift } from "jscodeshift";

import { isDriverReference } from "./astHelpers.js";

export interface DriverTrackingContext {
  /** Identifier names known to be driver-valued (generalizes the original `knownDriverNames`). */
  names: Set<string>;
  /** Property names (`ClassProperty` or getter `ClassMethod`) explicitly typed `WebDriver`/`Promise<WebDriver>`. */
  typedProperties: Set<string>;
  /** Method names whose 0-arg call is trusted as driver-valued. */
  returningMethods: Set<string>;
}

export function createDriverTrackingContext(): DriverTrackingContext {
  return {
    names: new Set(),
    typedProperties: new Set(["driver"]),
    returningMethods: new Set(["getDriver"]),
  };
}

/**
 * True when `typeAnnotationWrapper` (a `TSTypeAnnotation` node, i.e. the value
 * of a `.typeAnnotation`/`.returnType` field) references `WebDriver` directly
 * or as `Promise<WebDriver>`. Structural name match only, no import check.
 */
function referencesWebDriverType(typeAnnotationWrapper: any): boolean {
  const t = typeAnnotationWrapper?.typeAnnotation;
  if (!t || t.type !== "TSTypeReference" || t.typeName?.type !== "Identifier") return false;
  if (t.typeName.name === "WebDriver") return true;
  if (t.typeName.name === "Promise") {
    const inner = t.typeParameters?.params?.[0];
    return inner?.type === "TSTypeReference" && inner.typeName?.type === "Identifier" && inner.typeName.name === "WebDriver";
  }
  return false;
}

/**
 * Scans `ClassProperty` (instance and `static`, tolerating the `!`
 * definite-assignment assertion — it doesn't affect where the type
 * annotation lives) and getter `ClassMethod` declarations (`get driver():
 * WebDriver { ... }` — a distinct AST node from a plain property) for an
 * explicit WebDriver type, adding matching key names to `ctx.typedProperties`.
 */
export function collectTypedDriverProperties(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext): void {
  root.find(j.ClassProperty).forEach((path) => {
    const node = path.node as any;
    if (node.key?.type === "Identifier" && referencesWebDriverType(node.typeAnnotation)) {
      ctx.typedProperties.add(node.key.name);
    }
  });

  root.find(j.ClassMethod, { kind: "get" }).forEach((path) => {
    const node = path.node as any;
    if (node.key?.type === "Identifier" && referencesWebDriverType(node.returnType)) {
      ctx.typedProperties.add(node.key.name);
    }
  });
}

/**
 * Scans ordinary `ClassMethod` declarations (`kind: "method"`, excluding
 * get/set/constructor) for an explicit WebDriver/Promise<WebDriver> return
 * type, adding matching names to `ctx.returningMethods` on top of the seeded
 * `"getDriver"` default — this is the generalizing mechanism for a codebase's
 * own custom-named getter (e.g. `getWebDriver(): WebDriver`).
 */
export function collectDriverReturningMethods(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext): void {
  root.find(j.ClassMethod, { kind: "method" }).forEach((path) => {
    const node = path.node as any;
    if (node.key?.type === "Identifier" && referencesWebDriverType(node.returnType)) {
      ctx.returningMethods.add(node.key.name);
    }
  });
}

/**
 * One generic scan over every `Identifier` carrying a WebDriver-typed
 * `.typeAnnotation` — covers function/arrow/class-method params, the
 * `TSParameterProperty` constructor-shorthand form (its inner `Identifier`
 * carries the same `.typeAnnotation` shape, confirmed empirically — no
 * special-casing needed), and `VariableDeclarator` ids uniformly. Does not
 * overlap with `collectTypedDriverProperties`: a `ClassProperty`'s `.key`
 * never carries a `.typeAnnotation` (confirmed empirically — the type lives
 * on the `ClassProperty` node itself), so class fields are never double-counted here.
 */
export function collectExplicitlyTypedDriverBindings(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext): void {
  root.find(j.Identifier).forEach((path) => {
    const node = path.node as any;
    if (referencesWebDriverType(node.typeAnnotation)) {
      ctx.names.add(node.name);
    }
  });
}

/**
 * Single-pass provenance propagation: for every `const/let/var x = <expr>`
 * and every bare `x = <expr>` reassignment to a plain identifier, if `<expr>`
 * is already recognized as driver-valued (an already-tracked name, `this.driver`,
 * `X.getDriver()`, etc.), add `x` to `ctx.names` too. This one rule covers both
 * "alias of an already-known driver variable" and "assign-then-use of a getter
 * call" (`const driver = this.getDriver(); ...; driver.wait(...)`).
 *
 * Deliberately single-level only — no fixed-point iteration across chained
 * assignments (`const a = x.getDriver(); const b = a; const c = b;`). A
 * single top-to-bottom traversal may incidentally resolve some two-level
 * chains as a side effect of visiting nodes in source order, but that's
 * observed behavior, not a guarantee this function makes.
 */
export function propagateDriverProvenance(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext): void {
  root.find(j.VariableDeclarator).forEach((path) => {
    const node = path.node as any;
    if (node.id?.type === "Identifier" && node.init && isDriverReference(node.init, ctx)) {
      ctx.names.add(node.id.name);
    }
  });

  root.find(j.AssignmentExpression, { operator: "=" }).forEach((path) => {
    const node = path.node as any;
    if (node.left?.type === "Identifier" && isDriverReference(node.right, ctx)) {
      ctx.names.add(node.left.name);
    }
  });
}
