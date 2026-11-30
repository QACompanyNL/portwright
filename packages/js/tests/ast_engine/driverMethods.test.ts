import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

const SETUP = "const driver = await new Builder().forBrowser('chrome').build();\n";

describe("driver method mappings", () => {
  it("converts driver.get(url) to page.goto(url)", () => {
    const { code } = transform(`${SETUP}await driver.get('https://example.com');\n`);
    expect(code).toContain("page.goto('https://example.com')");
  });

  it("converts driver.getTitle() to page.title()", () => {
    const { code } = transform(`${SETUP}const t = await driver.getTitle();\n`);
    expect(code).toContain("page.title()");
  });

  it("converts driver.getCurrentUrl() to page.url() and drops the await", () => {
    const { code } = transform(`${SETUP}const u = await driver.getCurrentUrl();\n`);
    expect(code).toContain("const u = page.url();");
    expect(code).not.toContain("await page.url()");
  });

  it.each([
    ["back", "goBack"],
    ["forward", "goForward"],
    ["refresh", "reload"],
  ])("collapses driver.navigate().%s() to page.%s()", (source, target) => {
    const { code } = transform(`${SETUP}await driver.navigate().${source}();\n`);
    expect(code).toContain(`page.${target}()`);
    expect(code).not.toContain("navigate()");
  });

  it("removes driver.quit() entirely", () => {
    const { code, stats } = transform(`${SETUP}await driver.quit();\n`);
    expect(code).not.toContain("quit");
    expect(stats.cleanupsApplied).toBe(1);
  });

  it("removes driver.close() entirely", () => {
    const { code, stats } = transform(`${SETUP}await driver.close();\n`);
    expect(code).not.toContain(".close()");
    expect(stats.cleanupsApplied).toBe(1);
  });

  it("cleanly removes an un-braced if-guarded driver.quit() (found via real-world corpus validation)", () => {
    // `if (driver) await driver.quit();` puts the removed statement in a single required
    // AST field (IfStatement.consequent), not an array slot — a plain `j(path).remove()` there
    // falls back to preserving the if's test expression as a bare statement (`driver;`), leaving
    // confusing dead code with no TODO. removeStatement() (astHelpers.ts) special-cases this by
    // removing the whole guard when it has no `else`, since the guard's only purpose was gating
    // the now-removed call.
    const { code, stats } = transform(`${SETUP}if (driver) await driver.quit();\n`);
    expect(code).not.toContain("driver;");
    expect(code).not.toContain("if (");
    expect(code).not.toContain("quit");
    expect(stats.cleanupsApplied).toBe(1);
  });

  it("leaves an if/else-guarded driver.quit() alone rather than dropping the else branch", () => {
    const { code } = transform(`${SETUP}if (driver) { await driver.quit(); } else { console.log('no driver'); }\n`);
    expect(code).toContain("console.log('no driver')");
    expect(code).not.toContain("quit");
  });

  it("leaves a non-driver receiver's .get() untouched", () => {
    const { code } = transform("await somethingElse.get('x');\n");
    expect(code).toContain("somethingElse.get('x')");
  });

  it("keeps the original binding name working via a page alias, for anything not explicitly converted", () => {
    const { code } = transform(`${SETUP}await driver.switchTo().frame('f');\n`);
    expect(code).toContain("const driver = page;");
  });
});
