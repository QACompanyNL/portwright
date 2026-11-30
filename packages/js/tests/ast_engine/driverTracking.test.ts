import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("generalized driver-reference tracking", () => {
  it("recognizes a typed class property under the default name (regression guard)", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  driver: WebDriver;\n" +
        "  async m() { await this.driver.wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    // Receiver kept as `this.driver` (not forced to a bare `page`) — the property may be read
    // from a different scope than wherever the browser was initialized (see resolveDriverReceiver).
    expect(code).toContain("this.driver.locator('#x')");
  });

  it("recognizes a typed class property under a different name (e.g. _driver)", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  private _driver!: WebDriver;\n" +
        "  async m() { await this._driver.wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    expect(code).toContain("this._driver.locator('#x')");
  });

  it("recognizes a static class property (ClassName.driver)", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  static driver: WebDriver;\n" +
        "}\n" +
        "async function m() { await Foo.driver.wait(until.elementLocated(By.id('x')), 1000); }\n"
    );
    expect(code).toContain("Foo.driver.locator('#x')");
  });

  it("recognizes a getter accessor (get driver(): WebDriver), a distinct node shape from a plain property", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  get driver(): WebDriver { return this._driver; }\n" +
        "  async m() { await this.driver.wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    expect(code).toContain("this.driver.locator('#x')");
  });

  it("recognizes a nested singleton chain (ClassName.instance.driver) via the receiver-agnostic property check", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  static get instance(): Foo { return theInstance; }\n" +
        "  driver: WebDriver;\n" +
        "}\n" +
        "async function m() { await Foo.instance.driver.wait(until.elementLocated(By.id('x')), 1000); }\n"
    );
    expect(code).toContain("Foo.instance.driver.locator('#x')");
  });

  it("recognizes this.getDriver() with zero local WebDriver-typed declarations (the seeded hardcoded default)", () => {
    const { code } = transform(
      "class Foo extends WebElement {\n" +
        "  async m() { await this.getDriver().wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    expect(code).toContain("this.getDriver().locator('#x')");
  });

  it("propagates provenance through assign-then-use of a getter call", () => {
    const { code } = transform(
      "class Foo extends WebElement {\n" +
        "  async m() {\n" +
        "    const d = this.getDriver();\n" +
        "    await d.wait(until.elementLocated(By.id('x')), 1000);\n" +
        "  }\n" +
        "}\n"
    );
    expect(code).toContain("page.locator('#x')");
  });

  it("propagates provenance through a bare reassignment of a getter call", () => {
    const { code } = transform(
      "class Foo extends WebElement {\n" +
        "  async m() {\n" +
        "    let d;\n" +
        "    d = this.getDriver();\n" +
        "    await d.wait(until.elementLocated(By.id('x')), 1000);\n" +
        "  }\n" +
        "}\n"
    );
    expect(code).toContain("page.locator('#x')");
  });

  it("recognizes an explicitly-annotated variable declared then reassigned later (annotation path, not provenance)", () => {
    const { code } = transform(
      "class Foo extends WebElement {\n" +
        "  async m(x: any) {\n" +
        "    let driver: WebDriver;\n" +
        "    driver = x.getDriver();\n" +
        "    await driver.wait(until.elementLocated(By.id('x')), 1000);\n" +
        "  }\n" +
        "}\n"
    );
    expect(code).toContain("page.locator('#x')");
  });

  it("recognizes a custom-named getter with its own explicit return-type annotation", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  getWebDriver(): WebDriver { return this._d; }\n" +
        "  async m() { await this.getWebDriver().wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    expect(code).toContain("this.getWebDriver().locator('#x')");
  });

  it("recognizes an async getter with a Promise<WebDriver> return type", () => {
    const { code } = transform(
      "class Foo {\n" +
        "  async getWebDriver(): Promise<WebDriver> { return this._d; }\n" +
        "  async m() { await (await this.getWebDriver()).wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    expect(code).toContain("(await this.getWebDriver()).locator('#x')");
  });

  it("does NOT recognize a method with no explicit return-type annotation and not the hardcoded default name", () => {
    const { code, unconvertedPatterns } = transform(
      "class Foo {\n" +
        "  getThing() { return this.driver; }\n" +
        "  async m() { await this.getThing().wait(until.elementLocated(By.id('x')), 1000); }\n" +
        "}\n"
    );
    expect(code).toContain("this.getThing().wait(until.elementLocated(By.id('x')), 1000)");
    // Not recognized as a driver reference, so no wait_condition flag either — the one
    // pattern present is the residue detector (pass 7) independently catching the
    // now-stranded `By.id` reference, unrelated to driver-reference tracking.
    expect(unconvertedPatterns.filter((p) => p.patternType === "wait_condition")).toHaveLength(0);
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "selenium_residue" }));
  });

  it("documents the accepted flat/unscoped collision risk (unrelated same-named property in a different class)", () => {
    // Not real scoping anywhere in this engine — a WebDriver-typed `driver` property in one
    // class makes `driver`-named properties look driver-valued file-wide, even on an unrelated
    // class. This test pins down and documents that accepted trade-off, not a bug.
    const { code } = transform(
      "class Typed { driver: WebDriver; }\n" +
        "class Unrelated { driver: string; m() { return this.driver.wait(until.elementLocated(By.id('x')), 1000); } }\n"
    );
    expect(code).toContain("this.driver.locator('#x')");
  });

  it("broadens convertTeardown's deletion the same way as the other passes (confirmed decision)", () => {
    const { code } = transform(
      "class Foo extends WebElement {\n" + "  async m() { await this.getDriver().close(); }\n" + "}\n"
    );
    expect(code).not.toContain("getDriver().close()");
    expect(code).not.toContain(".close()");
  });

  it("documents observed (not guaranteed) behavior for a two-level provenance chain", () => {
    const { code } = transform(
      "class Foo extends WebElement {\n" +
        "  async m() {\n" +
        "    const a = this.getDriver();\n" +
        "    const b = a;\n" +
        "    await b.wait(until.elementLocated(By.id('x')), 1000);\n" +
        "  }\n" +
        "}\n"
    );
    // Single top-to-bottom pass happens to resolve this in-order chain as a side effect —
    // not a guarantee the design makes, just the observed behavior, pinned down here.
    expect(code).toContain("page.locator('#x')");
  });
});
