import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("explicit wait conversion (pass 2b)", () => {
  it("converts driver.wait(until.elementLocated(By.X(v)), timeout) to a bare locator", () => {
    const { code, stats, unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "const el = await driver.wait(until.elementLocated(By.id('username')), 10000);\n"
    );
    expect(code).toContain("page.locator('#username')");
    expect(code).not.toContain("driver.wait");
    expect(stats.actionsConverted).toBeGreaterThanOrEqual(1);
    expect(unconvertedPatterns).toHaveLength(0);
  });

  it("converts driver.wait(until.elementsLocated(By.X(v)), timeout) to locator(...).all()", () => {
    const { code, unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "const els = await driver.wait(until.elementsLocated(By.css('.item')), 10000);\n"
    );
    expect(code).toContain("page.locator('.item').all()");
    expect(unconvertedPatterns).toHaveLength(0);
  });

  it("leaves a non-literal locator value unconverted and flags wait_condition", () => {
    const { code, unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "await driver.wait(until.elementLocated(By.id(dynamicId)), 10000);\n"
    );
    expect(code).toContain("driver.wait(until.elementLocated(By.id(dynamicId))");
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "wait_condition" }));
  });

  it("leaves an element-based condition (no locator equivalent) flagged as wait_condition", () => {
    // until.elementIsVisible takes an already-resolved WebElement, not a locator —
    // JS's `until` module has no single-expression Playwright translation for this.
    const { unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "await driver.wait(until.elementIsVisible(el), 10000);\n"
    );
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "wait_condition" }));
  });
});
