import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("residue detector (pass 7 catch-all)", () => {
  it("flags a findElement(...) call using a custom/aliased locator helper (e.g. a lowercase `by` global)", () => {
    // Mirrors selenium-cucumber-js's convention of exposing locators via a
    // lowercase `by` helper object rather than the real `By` export — pass 2's
    // literal `By` name check doesn't match it, so this call is genuinely left
    // unconverted; previously that happened with zero TODO at all.
    const { code, stats, unconvertedPatterns } = transform("const el = await driver.findElement(by.css('.item'));\n");
    expect(code).toContain("driver.findElement(by.css('.item'))");
    expect(stats.locatorsConverted).toBe(0);
    expect(unconvertedPatterns).toContainEqual(
      expect.objectContaining({ patternType: "selenium_residue", codeSnippet: expect.stringContaining("findElement") })
    );
    expect(code).toMatch(/\/\/ TODO: \[portwright\]/);
  });

  it("flags findElements(...) left unconverted the same way as findElement(...)", () => {
    const { unconvertedPatterns } = transform("const els = await driver.findElements(by.css('.item'));\n");
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "selenium_residue" }));
  });

  it("flags a By.<strategy> reference stored in a variable and passed separately", () => {
    const { code, unconvertedPatterns } = transform(
      "const locator = By.id('username');\nconst el = await driver.findElement(locator);\n"
    );
    // Two distinct statements are involved — the locator definition and the
    // findElement call — each gets its own TODO.
    expect(unconvertedPatterns.length).toBeGreaterThanOrEqual(2);
    expect(unconvertedPatterns).toContainEqual(
      expect.objectContaining({ patternType: "selenium_residue", codeSnippet: expect.stringContaining("By.id") })
    );
    expect(code.match(/TODO: \[portwright\]/g)?.length).toBe(2);
  });

  it("flags a namespace-aliased By.<strategy> chain (e.g. sw.By.id(...))", () => {
    const { unconvertedPatterns } = transform(
      "const sw = require('selenium-webdriver');\n" + "const el = await driver.findElement(sw.By.id('username'));\n"
    );
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "selenium_residue" }));
  });

  it("does not flag a successfully-converted literal By.<strategy> locator", () => {
    const { code, unconvertedPatterns } = transform("const el = await driver.findElement(By.id('username'));\n");
    expect(code).toContain("driver.locator('#username')");
    expect(unconvertedPatterns).toHaveLength(0);
  });

  it("enriches Category A guidance with the resolved selector when a findElement arg is a class-property locator", () => {
    // Real-world POM shape (found via corpus validation): a locator declared once as a class
    // property, then read at the findElement call site instead of an inline By.X(...) literal.
    const { unconvertedPatterns } = transform(
      "class Page {\n" +
        "  constructor(driver) {\n" +
        "    this.driver = driver;\n" +
        "    this.passwordField = By.id('password');\n" +
        "  }\n" +
        "  async submit() {\n" +
        "    await this.driver.findElement(this.passwordField).sendKeys('x');\n" +
        "  }\n" +
        "}\n"
    );
    const findElementFlag = unconvertedPatterns.find((p) => p.codeSnippet.includes("findElement"));
    expect(findElementFlag?.suggestedFix).toContain("This argument resolves to By.id('password')");
    expect(findElementFlag?.suggestedFix).toContain("page.locator('#password')");
  });

  it("enriches Category B guidance by naming the custom helper(s) a locator is only ever passed into", () => {
    const { unconvertedPatterns } = transform(
      "class Page {\n" +
        "  constructor(driver) {\n" +
        "    this.driver = driver;\n" +
        "    this.emailField = By.id('username');\n" +
        "  }\n" +
        "  async type(locator, text) {\n" +
        "    const el = await this.driver.wait(until.elementLocated(locator), 5000);\n" +
        "    await el.sendKeys(text);\n" +
        "  }\n" +
        "  async fillEmail(value) {\n" +
        "    await this.type(this.emailField, value);\n" +
        "  }\n" +
        "}\n"
    );
    const declarationFlag = unconvertedPatterns.find((p) => p.codeSnippet === "By.id");
    expect(declarationFlag?.suggestedFix).toContain("is assigned to this.emailField");
    expect(declarationFlag?.suggestedFix).toContain("type(...)");
    expect(declarationFlag?.suggestedFix).toContain("can't trace locator values across function boundaries");
  });

  it("falls back to the generic Category B message when a bound locator has no other consumers", () => {
    // Declared and immediately used directly with findElement — no helper indirection, so
    // resolveLocatorBinding/findIndirectConsumerMethodNames finds nothing to name.
    const { unconvertedPatterns } = transform(
      "const locator = By.id('username');\nconst el = await driver.findElement(locator);\n"
    );
    const declarationFlag = unconvertedPatterns.find((p) => p.codeSnippet === "By.id");
    expect(declarationFlag?.suggestedFix).toBe(
      "By.id locator reference used outside a directly-recognized findElement(...)/findElements(...) call — convert to a Playwright selector string manually."
    );
  });

  it("does not resolve (falls back to the generic message) when a locator name is reassigned ambiguously", () => {
    const { unconvertedPatterns } = transform(
      "class Page {\n" +
        "  constructor(driver, useAltField) {\n" +
        "    this.driver = driver;\n" +
        "    this.field = By.id('a');\n" +
        "    if (useAltField) this.field = By.id('b');\n" +
        "  }\n" +
        "  async submit() {\n" +
        "    await this.driver.findElement(this.field).click();\n" +
        "  }\n" +
        "}\n"
    );
    const findElementFlag = unconvertedPatterns.find((p) => p.codeSnippet.includes("findElement"));
    expect(findElementFlag?.suggestedFix).not.toContain("resolves to");
    expect(findElementFlag?.suggestedFix).toContain("not recognized by the automatic locator converter");
  });

  it("does not double-flag a statement pass 6 already flagged with more specific guidance", () => {
    // A non-literal locator value keeps this unconverted by pass 2b (real conversion needs a
    // literal), so `wait_condition` fires — and `By.id` is still present for the residue
    // detector's Category B to potentially (but correctly shouldn't) also flag.
    const { code, unconvertedPatterns } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "await driver.wait(until.elementLocated(By.id(dynamicId)), 5000);\n"
    );
    const waitStatementTodos = code.match(/TODO: \[portwright\][^\n]*\n\s*await driver\.wait/g);
    expect(waitStatementTodos?.length ?? 1).toBe(1);
    expect(unconvertedPatterns.filter((p) => p.patternType === "wait_condition")).toHaveLength(1);
    expect(unconvertedPatterns.filter((p) => p.patternType === "selenium_residue")).toHaveLength(0);
  });
});
