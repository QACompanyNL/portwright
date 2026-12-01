import jscodeshift from "jscodeshift";
import type { ASTPath, Collection, JSCodeshift } from "jscodeshift";

import type { UnconvertedPattern } from "../reporting/models.js";
import { makeUnconvertedPattern } from "../reporting/models.js";
import { convertByLocatorToPlaywrightSelector } from "./locatorMappings.js";
import { ELEMENT_METHOD_MAPPINGS } from "./elementMethodMappings.js";
import { SELENIUM_KEYS_TO_PLAYWRIGHT } from "./keyMappings.js";
import {
  BROWSER_TYPE_FOR_SELENIUM_BROWSER,
  DRIVER_METHOD_MAPPINGS,
  NAVIGATE_METHOD_MAPPINGS,
  REMOVED_DRIVER_METHODS,
} from "./driverMethodMappings.js";
import type { PlaywrightBrowserType } from "./driverMethodMappings.js";
import { PLAYWRIGHT_LAUNCH_PACKAGE, SELENIUM_PACKAGE_NAME } from "./importMappings.js";
import {
  ACTIONS_GUIDANCE,
  COMPLEX_BROWSER_INIT_GUIDANCE,
  COOKIE_GUIDANCE,
  EXECUTE_SCRIPT_GUIDANCE,
  KEY_GUIDANCE,
  SELECT_GUIDANCE,
  SELECT_QUERY_GUIDANCE,
  SWITCH_TO_GUIDANCE,
  WAIT_GUIDANCE,
  WINDOW_HANDLE_GUIDANCE,
  WINDOW_SIZE_GUIDANCE,
} from "./todoMappings.js";
import {
  attachLeadingTodoComment,
  isDriverReference,
  isNameReferencedElsewhere,
  parseLiteral,
  quoteSelector,
  removeStatement,
  resolveDriverReceiver,
  unwrapToStatement,
} from "./astHelpers.js";
import { detectResidue } from "./residueDetector.js";
import { convertMochaFixtures } from "./mochaFixtures.js";
import {
  collectDriverReturningMethods,
  collectExplicitlyTypedDriverBindings,
  collectTypedDriverProperties,
  createDriverTrackingContext,
  propagateDriverProvenance,
} from "./driverTracking.js";
import type { DriverTrackingContext } from "./driverTracking.js";

export interface TransformStats {
  importsConverted: number;
  locatorsConverted: number;
  actionsConverted: number;
  cleanupsApplied: number;
  fixturesConverted: number;
}

export interface TransformResult {
  code: string;
  stats: TransformStats;
  unconvertedPatterns: UnconvertedPattern[];
}

// Only left where the fixture lift (mochaFixtures.ts) did not apply: it deletes
// a pure browser-setup beforeEach, and this comment with it
const BROWSER_INIT_TODO =
  "portwright converted this to Playwright's library-mode API (chromium.launch()). Only a Mocha or " +
  "Jest beforeEach that does nothing but set up the browser is moved onto @playwright/test fixtures; " +
  "this setup is not one. With the Playwright test runner, use the page fixture instead.";

export function transform(sourceText: string): TransformResult {
  const j = jscodeshift.withParser("ts");
  const root = j(sourceText);

  const stats: TransformStats = {
    importsConverted: 0,
    locatorsConverted: 0,
    actionsConverted: 0,
    cleanupsApplied: 0,
    fixturesConverted: 0,
  };
  const unconvertedPatterns: UnconvertedPattern[] = [];

  const ctx = createDriverTrackingContext();
  collectTypedDriverProperties(j, root, ctx);
  collectDriverReturningMethods(j, root, ctx);
  collectExplicitlyTypedDriverBindings(j, root, ctx);
  const browserTypesUsed = convertBrowserInit(j, root, ctx.names, stats);
  propagateDriverProvenance(j, root, ctx);

  convertTeardown(j, root, ctx, stats);
  convertLocators(j, root, ctx, stats);
  convertExplicitWaits(j, root, ctx, stats);
  convertElementMethods(j, root, stats);
  convertSelectDropdown(j, root, stats);
  convertDriverMethods(j, root, ctx, stats);
  convertImports(j, root, browserTypesUsed, stats);
  convertMochaFixtures(j, root, browserTypesUsed, stats, unconvertedPatterns);
  annotateUnconvertedPatterns(j, root, ctx, unconvertedPatterns);
  unconvertedPatterns.push(...detectResidue(j, root));

  return {
    code: root.toSource(),
    stats,
    unconvertedPatterns,
  };
}

interface BuilderChainInfo {
  browserType: PlaywrightBrowserType;
  /** True if the chain configures anything beyond the browser type (e.g. `.setChromeOptions()`,
   * `.setChromeService()`, `.usingServer()`) — auto-converting would silently drop that
   * configuration, so callers must treat this as "don't guess, flag instead". */
  hasExtraConfig: boolean;
}

/** Walks a `new Builder().forBrowser(x)...build()` chain to find the browser type argument. */
function getBuilderCallInfo(node: any): BuilderChainInfo | null {
  if (node?.type !== "CallExpression") return null;
  if (node.callee?.type !== "MemberExpression" || node.callee.property?.name !== "build") return null;

  let current = node.callee.object;
  let seleniumBrowserName: string | null = null;
  let hasExtraConfig = false;

  while (current) {
    if (current.type === "NewExpression" && current.callee?.type === "Identifier" && current.callee.name === "Builder") {
      break;
    }
    if (current.type === "CallExpression" && current.callee?.type === "MemberExpression") {
      if (current.callee.property?.name === "forBrowser" && current.arguments.length > 0) {
        const arg = current.arguments[0];
        if (arg.type === "StringLiteral" || arg.type === "Literal") {
          seleniumBrowserName = arg.value;
        }
      } else {
        hasExtraConfig = true;
      }
      current = current.callee.object;
      continue;
    }
    return null;
  }
  if (!current || current.type !== "NewExpression") return null;

  const browserType =
    (seleniumBrowserName && BROWSER_TYPE_FOR_SELENIUM_BROWSER[seleniumBrowserName]) || "chromium";
  return { browserType, hasExtraConfig };
}

/** Pass 1: `new Builder().forBrowser(x).build()` -> a `chromium.launch()` / `newPage()` pair. */
function convertBrowserInit(
  j: JSCodeshift,
  root: Collection<any>,
  knownDriverNames: Set<string>,
  stats: TransformStats
): Set<PlaywrightBrowserType> {
  const browserTypesUsed = new Set<PlaywrightBrowserType>();

  root
    .find(j.CallExpression, {
      callee: { type: "MemberExpression", property: { type: "Identifier", name: "build" } },
    })
    .forEach((path) => {
      const info = getBuilderCallInfo(path.node);
      // A chain configuring more than just the browser type (custom driver service, binary path,
      // launch args, etc.) is left completely untouched — flagged as `complex_browser_init` in
      // pass 6 instead, rather than silently dropping that configuration by guessing chromium.launch().
      if (!info || info.hasExtraConfig) return;

      let valueNode: any = path.node;
      let outerPath: ASTPath<any> = path;
      if (path.parentPath?.node?.type === "AwaitExpression") {
        valueNode = path.parentPath.node;
        outerPath = path.parentPath;
      }

      const consumerPath = outerPath.parentPath;
      const consumer = consumerPath?.node;
      let bindingName: string | null = null;
      let thisPropertyName: string | null = null;
      let statementPath: ASTPath<any> | null = null;

      if (consumer?.type === "VariableDeclarator" && consumer.id?.type === "Identifier") {
        bindingName = consumer.id.name;
        statementPath = unwrapToStatement(j, consumerPath);
      } else if (consumer?.type === "AssignmentExpression" && consumer.right === valueNode) {
        if (consumer.left.type === "Identifier") {
          bindingName = consumer.left.name;
        } else if (
          consumer.left.type === "MemberExpression" &&
          consumer.left.object?.type === "ThisExpression" &&
          consumer.left.property?.type === "Identifier"
        ) {
          thisPropertyName = consumer.left.property.name;
        }
        statementPath = unwrapToStatement(j, consumerPath);
      }

      if (!statementPath) return;

      const browserStmt = j(`const browser = await ${info.browserType}.launch();\n`).find(j.Statement).get(0).node;
      const pageStmt = j(`const page = await browser.newPage();\n`).find(j.Statement).get(0).node;
      attachLeadingTodoComment(j, pageStmt, BROWSER_INIT_TODO);

      const statements = [browserStmt, pageStmt];
      // Keep the original binding name alive as an alias to `page` — any leftover
      // reference (e.g. a TODO-flagged call this pass doesn't recognize) would
      // otherwise throw a ReferenceError instead of failing on the actual
      // unconverted API call, which is the whole point of flagging it as a TODO.
      if (bindingName) {
        statements.push(j(`const ${bindingName} = page;\n`).find(j.Statement).get(0).node);
      } else if (thisPropertyName) {
        statements.push(j(`this.${thisPropertyName} = page;\n`).find(j.Statement).get(0).node);
      }

      j(statementPath).replaceWith(statements);

      if (bindingName) {
        knownDriverNames.add(bindingName);
      }
      browserTypesUsed.add(info.browserType);
      stats.actionsConverted += 1;
    });

  return browserTypesUsed;
}

/**
 * `driver.quit()` / `driver.close()` -> the whole statement removed.
 *
 * Uses the same generalized `isDriverReference` as every other gated pass —
 * unlike those, this one deletes a whole statement rather than converting it,
 * so broadened recognition also broadens which statements get silently
 * removed (e.g. `this.getDriver().close()` now qualifies, not just a bare
 * `driver.close()`). Deliberately kept consistent with the other 5 gate
 * sites rather than left on the old narrow check.
 */
function convertTeardown(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext, stats: TransformStats): void {
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      return REMOVED_DRIVER_METHODS.has(callee.property.name) && isDriverReference(callee.object, ctx);
    })
    .forEach((path) => {
      const statementPath = unwrapToStatement(j, path);
      removeStatement(j, statementPath);
      stats.cleanupsApplied += 1;
    });
}

/**
 * Given a `By.<strategy>('literal')` call node, returns the strategy name and
 * literal value if recognized, else null (non-literal value, non-`By`
 * receiver, or not a call at all — all left untouched, a documented residue
 * gap the residue detector's Category A/B cover). Shared between pass 2
 * (locator conversion) and pass 2b (explicit-wait conversion).
 */
function parseByLocatorCall(node: any): { strategy: string; value: string } | null {
  if (node?.type !== "CallExpression") return null;
  const callee = node.callee;
  if (
    callee?.type !== "MemberExpression" ||
    callee.object?.type !== "Identifier" ||
    callee.object.name !== "By" ||
    callee.property?.type !== "Identifier"
  ) {
    return null;
  }
  const valueArg = node.arguments[0];
  if (!valueArg || (valueArg.type !== "StringLiteral" && valueArg.type !== "Literal")) return null;
  return { strategy: callee.property.name, value: valueArg.value };
}

/** Pass 2: `By.*` locators inside `findElement`/`findElements` -> `page.locator(...)`/`.all()`. */
function convertLocators(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext, stats: TransformStats): void {
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      return (
        (callee.property.name === "findElement" || callee.property.name === "findElements") &&
        path.node.arguments.length === 1
      );
    })
    .forEach((path) => {
      const outerCall = path.node as any;
      const callee = outerCall.callee as any;
      const parsed = parseByLocatorCall(outerCall.arguments[0]);
      if (!parsed) return;

      const selectorValue = convertByLocatorToPlaywrightSelector(parsed.strategy, parsed.value);
      const literalNode = parseLiteral(j, quoteSelector(selectorValue));

      const receiverNode = isDriverReference(callee.object, ctx) ? resolveDriverReceiver(j, callee.object) : callee.object;
      const locatorCall = j.callExpression(j.memberExpression(receiverNode, j.identifier("locator")), [literalNode]);
      const replacement =
        callee.property.name === "findElements"
          ? j.callExpression(j.memberExpression(locatorCall, j.identifier("all")), [])
          : locatorCall;

      j(path).replaceWith(replacement);
      stats.locatorsConverted += 1;
    });
}

/**
 * Pass 2b: `driver.wait(until.elementLocated/elementsLocated(By.X(v)), timeout)` ->
 * the Playwright locator directly, since Playwright auto-waits on locator actions.
 * Mirrors Python's `WebDriverWait(...).until(EC.presence_of_element_located(...))`
 * handling, scoped down to the two `until.*` functions that take a locator
 * directly — JS's `until` module (`selenium-webdriver/lib/until`) has no
 * locator-taking equivalent for visibility/clickability/invisibility; those take
 * an already-resolved WebElement instead, a structurally different shape with no
 * single-expression Playwright translation, so they're left flagged via the
 * existing generic `wait_condition` TODO in pass 6 rather than guessed at.
 */
function convertExplicitWaits(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext, stats: TransformStats): void {
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier", name: "wait" } } })
    .filter((path) => isDriverReference((path.node.callee as any).object, ctx))
    .forEach((path) => {
      const conditionArg = path.node.arguments[0] as any;
      if (conditionArg?.type !== "CallExpression") return;
      const condCallee = conditionArg.callee;
      if (
        condCallee?.type !== "MemberExpression" ||
        condCallee.object?.type !== "Identifier" ||
        condCallee.object.name !== "until" ||
        condCallee.property?.type !== "Identifier"
      ) {
        return;
      }
      const conditionName = condCallee.property.name as string;
      if (conditionName !== "elementLocated" && conditionName !== "elementsLocated") return;

      const parsed = parseByLocatorCall(conditionArg.arguments[0]);
      if (!parsed) return; // non-literal/unrecognized locator — left for `wait_condition` to flag

      const selectorValue = convertByLocatorToPlaywrightSelector(parsed.strategy, parsed.value);
      const literalNode = parseLiteral(j, quoteSelector(selectorValue));
      const receiverNode = resolveDriverReceiver(j, (path.node.callee as any).object);
      const locatorCall = j.callExpression(j.memberExpression(receiverNode, j.identifier("locator")), [literalNode]);
      const replacement =
        conditionName === "elementsLocated"
          ? j.callExpression(j.memberExpression(locatorCall, j.identifier("all")), [])
          : locatorCall;

      j(path).replaceWith(replacement);
      stats.actionsConverted += 1;
    });
}

/** Pass 3: WebElement methods -> Locator methods. Not receiver-gated (mirrors Python's own looseness here). */
function convertElementMethods(j: JSCodeshift, root: Collection<any>, stats: TransformStats): void {
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .forEach((path) => {
      const callee = path.node.callee as any;
      const methodName = callee.property.name as string;
      if (!Object.hasOwn(ELEMENT_METHOD_MAPPINGS, methodName)) return;

      if (methodName === "sendKeys") {
        const arg = path.node.arguments[0] as any;
        const isKeyConstant = arg?.type === "MemberExpression" && arg.object?.type === "Identifier" && arg.object.name === "Key";
        if (isKeyConstant) {
          const playwrightKey = Object.hasOwn(SELENIUM_KEYS_TO_PLAYWRIGHT, arg.property.name)
            ? SELENIUM_KEYS_TO_PLAYWRIGHT[arg.property.name as string]
            : null;
          if (!playwrightKey) return; // unrecognized Key.* name — left untouched, flagged as `key_constant` TODO in pass 6
          callee.property = j.identifier("press");
          path.node.arguments = [j.stringLiteral(playwrightKey)];
          stats.actionsConverted += 1;
          return;
        }
        callee.property = j.identifier("fill");
        stats.actionsConverted += 1;
        return;
      }

      if (methodName === "getAttribute") {
        const arg = path.node.arguments[0];
        const isValueArg = arg && (arg.type === "StringLiteral" || arg.type === "Literal") && arg.value === "value";
        if (isValueArg) {
          callee.property = j.identifier("inputValue");
          path.node.arguments = [];
        }
        stats.actionsConverted += 1;
        return;
      }

      callee.property = j.identifier(ELEMENT_METHOD_MAPPINGS[methodName]);
      stats.actionsConverted += 1;
    });
}

const SELECT_OPTION_KEYWORD_FOR_METHOD: Record<string, string> = {
  selectByValue: "value",
  selectByVisibleText: "label",
  selectByIndex: "index",
};

/**
 * True when `node` is a genuine `new Select(locator)` construction, and returns
 * its locator argument if so. Matches Python's exact scope for this feature
 * (`_is_select_call`/`_transform_select_dropdown_call`): only the inline
 * `new Select(x).selectByValue(v)` shape is recognized — a two-statement
 * `const select = new Select(x); select.selectByValue(v)` isn't tracked, mirroring
 * Python's own accepted scope limit here (no cross-statement Select-binding tracking).
 */
function getSelectConstructorArg(node: any): any | null {
  if (node?.type !== "NewExpression" || node.callee?.type !== "Identifier" || node.callee.name !== "Select") {
    return null;
  }
  return node.arguments[0] ?? null;
}

/**
 * Pass 3b: `new Select(locator).selectByValue/selectByVisibleText/selectByIndex(v)` /
 * `.deselectAll()` -> `locator.selectOption(...)`. Mirrors Python's identical scope
 * and behavior (`ast_engine/visitors/call_visitor.py::_transform_select_dropdown_call`).
 * `deselectByValue/deselectByVisibleText/deselectByIndex` (no incremental-deselect
 * equivalent) and `getOptions`/`getAllSelectedOptions`/`getFirstSelectedOption` (no
 * enumeration equivalent) are deliberately left unconverted here — flagged by pass 6
 * instead, matching Python's `select_deselect`/`select_property` TODO categories.
 */
function convertSelectDropdown(j: JSCodeshift, root: Collection<any>, stats: TransformStats): void {
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .forEach((path) => {
      const callee = path.node.callee as any;
      const methodName = callee.property.name as string;
      const locatorArg = getSelectConstructorArg(callee.object);
      if (!locatorArg) return;

      if (methodName === "deselectAll") {
        j(path).replaceWith(
          j.callExpression(j.memberExpression(locatorArg, j.identifier("selectOption")), [j.arrayExpression([])])
        );
        stats.actionsConverted += 1;
        return;
      }

      const optionKeyword = SELECT_OPTION_KEYWORD_FOR_METHOD[methodName];
      if (!optionKeyword || path.node.arguments.length === 0) return;

      // Built by parsing real source text (like parseLiteral/astHelpers does) rather than
      // raw AST builders — recast pretty-prints a freshly-builder-constructed ObjectExpression
      // across multiple lines by default, which is needless noise for a one-property object.
      const locatorSource = j(locatorArg).toSource();
      const argSource = j(path.node.arguments[0]).toSource();
      const replacement = j(`${locatorSource}.selectOption({ ${optionKeyword}: ${argSource} });\n`)
        .find(j.CallExpression)
        .get(0).node;

      j(path).replaceWith(replacement);
      stats.actionsConverted += 1;
    });
}

/** Pass 4: WebDriver methods -> Page methods, gated on the generalized `isDriverReference`. */
function convertDriverMethods(j: JSCodeshift, root: Collection<any>, ctx: DriverTrackingContext, stats: TransformStats): void {
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      const methodName = callee.property.name as string;
      if (!Object.hasOwn(NAVIGATE_METHOD_MAPPINGS, methodName)) return false;
      const navCall = callee.object;
      return (
        navCall?.type === "CallExpression" &&
        navCall.callee?.type === "MemberExpression" &&
        navCall.callee.property?.name === "navigate" &&
        isDriverReference(navCall.callee.object, ctx)
      );
    })
    .forEach((path) => {
      const callee = path.node.callee as any;
      const methodName = callee.property.name as string;
      const navCall = callee.object as any;
      callee.object = resolveDriverReceiver(j, navCall.callee.object);
      callee.property = j.identifier(NAVIGATE_METHOD_MAPPINGS[methodName]);
      stats.actionsConverted += 1;
    });

  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      return Object.hasOwn(DRIVER_METHOD_MAPPINGS, callee.property.name) && isDriverReference(callee.object, ctx);
    })
    .forEach((path) => {
      const callee = path.node.callee as any;
      const methodName = callee.property.name as string;
      callee.object = resolveDriverReceiver(j, callee.object);
      callee.property = j.identifier(DRIVER_METHOD_MAPPINGS[methodName]);
      stats.actionsConverted += 1;

      if (methodName === "getCurrentUrl" && path.parentPath?.node?.type === "AwaitExpression") {
        j(path.parentPath).replaceWith(path.node);
      }
    });
}

/** Pass 5: `selenium-webdriver` import/require removed; `playwright` launcher import added iff browser-init fired. */
function convertImports(
  j: JSCodeshift,
  root: Collection<any>,
  browserTypesUsed: Set<PlaywrightBrowserType>,
  stats: TransformStats
): void {
  let seleniumImportRemoved = false;

  root.find(j.ImportDeclaration, { source: { value: SELENIUM_PACKAGE_NAME } }).forEach((path) => {
    const originalCount = path.node.specifiers?.length ?? 0;
    const keptSpecifiers = (path.node.specifiers ?? []).filter((spec: any) => {
      const localName = spec.local?.name;
      return !localName || isNameReferencedElsewhere(j, root, path.node, localName);
    });

    if (keptSpecifiers.length === 0) {
      j(path).remove();
      seleniumImportRemoved = true;
    } else if (keptSpecifiers.length < originalCount) {
      path.node.specifiers = keptSpecifiers;
      seleniumImportRemoved = true;
    }
    // else: every imported name is still referenced (e.g. a TODO-flagged `Key.*` usage) — leave the import alone.
  });

  root
    .find(j.VariableDeclarator, {
      init: { type: "CallExpression", callee: { type: "Identifier", name: "require" } },
    })
    .filter((path) => {
      const arg = (path.node.init as any)?.arguments?.[0];
      return arg && (arg.type === "StringLiteral" || arg.type === "Literal") && arg.value === SELENIUM_PACKAGE_NAME;
    })
    .forEach((path) => {
      const id = path.node.id as any;

      if (id.type !== "ObjectPattern") {
        // e.g. `const selenium = require('selenium-webdriver');` — a namespace-style binding.
        if (id.type === "Identifier" && !isNameReferencedElsewhere(j, root, id, id.name)) {
          const statementPath = unwrapToStatement(j, path);
          j(statementPath).remove();
          seleniumImportRemoved = true;
        }
        return;
      }

      const originalCount = id.properties.length;
      const keptProperties = id.properties.filter((prop: any) => {
        const localName = prop.value?.name ?? prop.key?.name;
        return !localName || isNameReferencedElsewhere(j, root, id, localName);
      });

      if (keptProperties.length === 0) {
        const statementPath = unwrapToStatement(j, path);
        j(statementPath).remove();
        seleniumImportRemoved = true;
      } else if (keptProperties.length < originalCount) {
        id.properties = keptProperties;
        seleniumImportRemoved = true;
      }
    });

  if (seleniumImportRemoved) {
    stats.importsConverted += 1;
  }

  if (browserTypesUsed.size > 0) {
    const specifiers = Array.from(browserTypesUsed).map((name) => j.importSpecifier(j.identifier(name), j.identifier(name)));
    const playwrightImport = j.importDeclaration(specifiers, j.stringLiteral(PLAYWRIGHT_LAUNCH_PACKAGE));
    root.get().node.program.body.unshift(playwrightImport);
    stats.importsConverted += 1;
  }
}

function isChainedCall(node: any, innerMethodName: string): boolean {
  return (
    node?.type === "CallExpression" &&
    node.callee?.type === "MemberExpression" &&
    node.callee.property?.type === "Identifier" &&
    node.callee.property.name === innerMethodName
  );
}

const SELECT_METHOD_PATTERN = /^(select|deselect)(By[A-Z]\w*|All)$/;
const SELECT_QUERY_METHOD_NAMES = new Set(["getOptions", "getAllSelectedOptions", "getFirstSelectedOption"]);
const WINDOW_HANDLE_METHOD_PATTERN = /windowHandle/i;

function flagPattern(
  j: JSCodeshift,
  path: ASTPath<any>,
  patternType: string,
  suggestedFix: string,
  unconvertedPatterns: UnconvertedPattern[]
): void {
  const statementPath = unwrapToStatement(j, path);
  attachLeadingTodoComment(j, statementPath.node, suggestedFix);
  const loc = (path.node as any).loc;
  unconvertedPatterns.push(
    makeUnconvertedPattern({
      patternType,
      codeSnippet: j(path).toSource(),
      lineNumbers: loc ? [loc.start.line] : null,
      suggestedFix,
    })
  );
}

/** Pass 6: everything left over from the scope table gets a TODO comment + `UnconvertedPattern`. */
function annotateUnconvertedPatterns(
  j: JSCodeshift,
  root: Collection<any>,
  ctx: DriverTrackingContext,
  unconvertedPatterns: UnconvertedPattern[]
): void {
  // complex_browser_init: new Builder() chains configuring more than just the browser type —
  // pass 1 deliberately skips these rather than silently dropping the extra configuration.
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier", name: "build" } } })
    .filter((path) => {
      const info = getBuilderCallInfo(path.node);
      return info !== null && info.hasExtraConfig;
    })
    .forEach((path) => flagPattern(j, path, "complex_browser_init", COMPLEX_BROWSER_INIT_GUIDANCE, unconvertedPatterns));

  // switch_to: driver.switchTo().frame/window/alert(...)
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      return Object.hasOwn(SWITCH_TO_GUIDANCE, callee.property.name) && isChainedCall(callee.object, "switchTo");
    })
    .forEach((path) => {
      const leaf = (path.node.callee as any).property.name as string;
      flagPattern(j, path, "switch_to", SWITCH_TO_GUIDANCE[leaf], unconvertedPatterns);
    });

  // cookie_management: driver.manage().addCookie/getCookies/getCookie/deleteAllCookies/deleteCookie(...)
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      return Object.hasOwn(COOKIE_GUIDANCE, callee.property.name) && isChainedCall(callee.object, "manage");
    })
    .forEach((path) => {
      const leaf = (path.node.callee as any).property.name as string;
      flagPattern(j, path, "cookie_management", COOKIE_GUIDANCE[leaf], unconvertedPatterns);
    });

  // key_constant: element.sendKeys(Key.X)
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier", name: "sendKeys" } } })
    .filter((path) => {
      const arg = path.node.arguments[0] as any;
      return arg?.type === "MemberExpression" && arg.object?.type === "Identifier" && arg.object.name === "Key";
    })
    .forEach((path) => flagPattern(j, path, "key_constant", KEY_GUIDANCE, unconvertedPatterns));

  // wait_condition: driver.wait(until.X(...))
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier", name: "wait" } } })
    .filter((path) => isDriverReference((path.node.callee as any).object, ctx))
    .forEach((path) => flagPattern(j, path, "wait_condition", WAIT_GUIDANCE, unconvertedPatterns));

  // execute_script: driver.executeScript/executeAsyncScript(...)
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const callee = path.node.callee as any;
      return (
        (callee.property.name === "executeScript" || callee.property.name === "executeAsyncScript") &&
        isDriverReference(callee.object, ctx)
      );
    })
    .forEach((path) => flagPattern(j, path, "execute_script", EXECUTE_SCRIPT_GUIDANCE, unconvertedPatterns));

  // select_operation: (de)selectByX/deselectAll not recognized by pass 3b (e.g. a
  // non-Select receiver, or the two-statement Select-binding shape it doesn't track)
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => SELECT_METHOD_PATTERN.test((path.node.callee as any).property.name))
    .forEach((path) => flagPattern(j, path, "select_operation", SELECT_GUIDANCE, unconvertedPatterns));

  // select_query: new Select(x).getOptions()/getAllSelectedOptions()/getFirstSelectedOption() —
  // Playwright's Locator has no enumeration equivalent. Gated on a genuine Select receiver
  // (unlike select_operation above) since these method names are generic enough to collide
  // with unrelated APIs.
  root
    .find(j.CallExpression, {
      callee: { type: "MemberExpression", property: { type: "Identifier" } },
    })
    .filter((path) => {
      const callee = path.node.callee as any;
      return (
        SELECT_QUERY_METHOD_NAMES.has(callee.property.name) && getSelectConstructorArg(callee.object) !== null
      );
    })
    .forEach((path) => flagPattern(j, path, "select_query", SELECT_QUERY_GUIDANCE, unconvertedPatterns));

  // action_chain: driver.actions()....perform()
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier", name: "perform" } } })
    .forEach((path) => flagPattern(j, path, "action_chain", ACTIONS_GUIDANCE, unconvertedPatterns));

  // window_handle: driver.getWindowHandle()/getAllWindowHandles() etc.
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => WINDOW_HANDLE_METHOD_PATTERN.test((path.node.callee as any).property.name))
    .forEach((path) => flagPattern(j, path, "window_handle", WINDOW_HANDLE_GUIDANCE, unconvertedPatterns));

  // window_size: driver.manage().window().setSize/maximize/minimize/fullscreen/getRect/setRect(...)
  root
    .find(j.CallExpression, { callee: { type: "MemberExpression", property: { type: "Identifier" } } })
    .filter((path) => {
      const windowCall = (path.node.callee as any).object;
      return isChainedCall(windowCall, "window") && isChainedCall(windowCall?.callee?.object, "manage");
    })
    .forEach((path) => flagPattern(j, path, "window_size", WINDOW_SIZE_GUIDANCE, unconvertedPatterns));
}
