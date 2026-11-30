import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("TODO-only categories", () => {
  it("flags switchTo().frame(...) as switch_to", () => {
    const { code, unconvertedPatterns } = transform("await driver.switchTo().frame('f');\n");
    expect(code).toMatch(/\/\/ TODO: \[portwright\] Use page\.frameLocator/);
    expect(unconvertedPatterns).toHaveLength(1);
    expect(unconvertedPatterns[0]).toMatchObject({
      patternType: "switch_to",
      codeSnippet: "driver.switchTo().frame('f')",
      lineNumbers: [1],
    });
  });

  it("flags manage().addCookie(...) as cookie_management", () => {
    const { unconvertedPatterns } = transform("await driver.manage().addCookie({ name: 'a', value: 'b' });\n");
    expect(unconvertedPatterns[0]).toMatchObject({ patternType: "cookie_management" });
  });

  it("flags sendKeys(Key.X) as key_constant when the key isn't in the mapping table", () => {
    const { unconvertedPatterns } = transform("await elem.sendKeys(Key.PAUSE);\n");
    expect(unconvertedPatterns[0]).toMatchObject({ patternType: "key_constant" });
  });

  it("flags driver.wait(until.X(...)) as wait_condition for a condition with no direct locator equivalent", () => {
    const { unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "await driver.wait(until.titleIs('Home'), 5000);\n"
    );
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "wait_condition" }));
  });

  it("flags executeScript(...) as execute_script", () => {
    const { unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "await driver.executeScript('return 1;');\n"
    );
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "execute_script" }));
  });

  it("flags selectByVisibleText(...) as select_operation", () => {
    const { unconvertedPatterns } = transform("await select.selectByVisibleText('Option A');\n");
    expect(unconvertedPatterns[0]).toMatchObject({ patternType: "select_operation" });
  });

  it("flags actions().perform() as action_chain", () => {
    const { unconvertedPatterns } = transform("await driver.actions().click(elem).perform();\n");
    expect(unconvertedPatterns[0]).toMatchObject({ patternType: "action_chain" });
  });

  it("flags getWindowHandle() as window_handle", () => {
    const { unconvertedPatterns } = transform("const h = await driver.getWindowHandle();\n");
    expect(unconvertedPatterns[0]).toMatchObject({ patternType: "window_handle" });
  });

  it("flags manage().window().maximize() as window_size", () => {
    const { unconvertedPatterns } = transform("await driver.manage().window().maximize();\n");
    expect(unconvertedPatterns[0]).toMatchObject({ patternType: "window_size" });
  });

  it("suggestedFix is non-empty for every flagged pattern", () => {
    const { unconvertedPatterns } = transform("await driver.switchTo().alert().accept();\n");
    for (const pattern of unconvertedPatterns) {
      expect(pattern.suggestedFix.length).toBeGreaterThan(0);
    }
  });
});
