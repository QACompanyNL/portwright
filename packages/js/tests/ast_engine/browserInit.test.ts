import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("browser init conversion", () => {
  it.each([
    ["chrome", "chromium"],
    ["firefox", "firefox"],
    ["safari", "webkit"],
    ["MicrosoftEdge", "chromium"],
  ])("maps forBrowser('%s') to %s.launch()", (seleniumBrowser, playwrightType) => {
    const { code } = transform(`const driver = await new Builder().forBrowser('${seleniumBrowser}').build();\n`);
    expect(code).toContain(`await ${playwrightType}.launch()`);
    expect(code).toContain("await browser.newPage()");
  });

  it("defaults to chromium when forBrowser is absent", () => {
    const { code } = transform("const driver = await new Builder().build();\n");
    expect(code).toContain("await chromium.launch()");
  });

  it("supports the bare-variable binding form and keeps later references working", () => {
    const { code, stats } = transform(
      "const driver = await new Builder().forBrowser('chrome').build();\n" + "await driver.get('https://x.com');\n"
    );
    expect(code).toContain("const driver = page;");
    expect(code).toContain("page.goto('https://x.com')");
    expect(stats.actionsConverted).toBeGreaterThanOrEqual(2);
  });

  it("supports the this.driver = ... assignment form", () => {
    const { code } = transform("this.driver = await new Builder().forBrowser('chrome').build();\n");
    expect(code).toContain("const browser = await chromium.launch();");
    expect(code).toContain("const page = await browser.newPage();");
    expect(code).toContain("this.driver = page;");
  });

  it("attaches a TODO comment noting @playwright/test fixtures are deferred", () => {
    const { code } = transform("const driver = await new Builder().forBrowser('chrome').build();\n");
    expect(code).toMatch(/\/\/ TODO: \[portwright\].*@playwright\/test/);
  });

  describe("Builder() chains with extra configuration", () => {
    // Regression test: a real-world Builder() chain configuring a custom driver service and Chrome
    // options (e.g. `.setChromeService(...)`, `.setChromeOptions(...)`) was being silently collapsed
    // into a bare `chromium.launch()`, discarding load-bearing config (binary path, launch args, etc.)
    // with zero indication anything was lost. Any chain link besides forBrowser()/build() must now
    // leave the whole call untouched and get flagged instead of guessed at.
    const source =
      "const driver = await new Builder()\n" +
      "  .setChromeService(new ServiceBuilder(path))\n" +
      "  .forBrowser('chrome')\n" +
      "  .setChromeOptions(options)\n" +
      "  .build();\n";

    it("leaves the whole chain untouched rather than dropping the extra configuration", () => {
      const { code } = transform(source);
      expect(code).toContain("new Builder()");
      expect(code).toContain(".setChromeService(new ServiceBuilder(path))");
      expect(code).toContain(".setChromeOptions(options)");
      expect(code).not.toContain("chromium.launch()");
    });

    it("flags it as complex_browser_init instead of silently succeeding", () => {
      const { unconvertedPatterns } = transform(source);
      expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "complex_browser_init" }));
    });
  });
});
