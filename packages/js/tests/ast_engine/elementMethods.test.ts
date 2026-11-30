import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("element method mappings", () => {
  it.each([
    ["clear", "clear"],
    ["click", "click"],
    ["submit", "click"],
    ["getText", "innerText"],
    ["isDisplayed", "isVisible"],
    ["isEnabled", "isEnabled"],
    ["isSelected", "isChecked"],
  ])("converts elem.%s() to elem.%s()", (source, target) => {
    const { code, stats } = transform(`await elem.${source}();\n`);
    expect(code).toContain(`elem.${target}()`);
    expect(stats.actionsConverted).toBe(1);
  });

  it("converts sendKeys(text) to fill(text)", () => {
    const { code } = transform("await elem.sendKeys('hello');\n");
    expect(code).toContain("elem.fill('hello')");
  });

  it("converts a recognized sendKeys(Key.X) to press(...)", () => {
    const { code, stats } = transform("await elem.sendKeys(Key.ENTER);\n");
    expect(code).toContain('elem.press("Enter")');
    expect(stats.actionsConverted).toBe(1);
  });

  it("leaves sendKeys(Key.X) untouched for an unrecognized key (key_constant TODO pass)", () => {
    const { code, stats } = transform("await elem.sendKeys(Key.PAUSE);\n");
    expect(code).toContain("elem.sendKeys(Key.PAUSE)");
    expect(stats.actionsConverted).toBe(0);
  });

  it("converts getAttribute('value') to inputValue()", () => {
    const { code } = transform("await elem.getAttribute('value');\n");
    expect(code).toContain("elem.inputValue()");
  });

  it("leaves getAttribute with a different argument as getAttribute", () => {
    const { code } = transform("await elem.getAttribute('href');\n");
    expect(code).toContain("elem.getAttribute('href')");
  });
});
