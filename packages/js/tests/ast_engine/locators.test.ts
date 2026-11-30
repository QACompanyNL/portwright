import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("locator strategies", () => {
  it.each([
    ["id", "username", "#username"],
    ["name", "username", '[name="username"]'],
    ["className", "btn", ".btn"],
    ["tagName", "input", "input"],
    ["css", ".btn.primary", ".btn.primary"],
    ["xpath", "//div", "//div"],
    ["linkText", "Click here", "text=Click here"],
    ["partialLinkText", "Click", "text*=Click"],
  ])("converts By.%s(...) to the matching Playwright selector", (strategy, value, expectedSelector) => {
    const { code, stats } = transform(`const el = await driver.findElement(By.${strategy}('${value}'));\n`);
    expect(code).toContain(`driver.locator('${expectedSelector}')`);
    expect(stats.locatorsConverted).toBe(1);
  });

  it("converts findElements to .locator(...).all()", () => {
    const { code, stats } = transform(`const els = await driver.findElements(By.css('.item'));\n`);
    expect(code).toContain("driver.locator('.item').all()");
    expect(stats.locatorsConverted).toBe(1);
  });

  it("passes through an unknown By strategy's raw value", () => {
    const { code, stats } = transform(`const el = await driver.findElement(By.custom('foo'));\n`);
    expect(code).toContain("driver.locator('foo')");
    expect(stats.locatorsConverted).toBe(1);
  });

  it("renames the receiver to page when it is a known driver binding", () => {
    const { code } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "const el = await driver.findElement(By.id('username'));\n"
    );
    expect(code).toContain("page.locator('#username')");
  });

  it("leaves a non-literal locator value unconverted but flags it as residue", () => {
    const { code, stats, unconvertedPatterns } = transform("const el = await driver.findElement(By.id(dynamicId));\n");
    expect(code).toContain("driver.findElement(By.id(dynamicId))");
    expect(stats.locatorsConverted).toBe(0);
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "selenium_residue" }));
    expect(code).toMatch(/\/\/ TODO: \[portwright\]/);
  });
});
