import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

const MOCHA_SUITE =
  "import { Builder, By } from 'selenium-webdriver';\n" +
  "\n" +
  "describe('Login', function () {\n" +
  "  let driver;\n" +
  "\n" +
  "  beforeEach(async function () {\n" +
  "    driver = await new Builder().forBrowser('chrome').build();\n" +
  "  });\n" +
  "\n" +
  "  afterEach(async function () {\n" +
  "    await driver.quit();\n" +
  "  });\n" +
  "\n" +
  "  it('logs in', async function () {\n" +
  "    await driver.get('https://example.com');\n" +
  "    const username = await driver.findElement(By.name('username'));\n" +
  "    await username.sendKeys('testuser');\n" +
  "  });\n" +
  "});\n";

describe("Mocha/Jest fixture lift (v2)", () => {
  it("rewrites describe/it and drops the browser-init/teardown hooks", () => {
    const { code, stats } = transform(MOCHA_SUITE);

    expect(code).toContain("test.describe('Login', function () {");
    expect(code).toContain("test('logs in', async function({ page }) {");
    expect(code).not.toContain("beforeEach");
    expect(code).not.toContain("afterEach");
    expect(code).not.toContain("let driver;");
    expect(code).not.toContain("driver");
    expect(stats.fixturesConverted).toBe(1);
  });

  it("imports test from @playwright/test and drops the now-unused playwright launch import", () => {
    const { code } = transform(MOCHA_SUITE);
    expect(code).toContain('import { test } from "@playwright/test";');
    expect(code).not.toMatch(/from "playwright"/);
  });

  it("still converts the it() body's driver calls to page calls", () => {
    const { code } = transform(MOCHA_SUITE);
    expect(code).toContain("await page.goto('https://example.com');");
    expect(code).toContain('page.locator(\'[name="username"]\')');
    expect(code).toContain("await username.fill('testuser');");
  });

  it("merges into an existing @playwright/test import instead of duplicating it", () => {
    const source = "import { expect } from '@playwright/test';\n" + MOCHA_SUITE;
    const { code } = transform(source);
    const testImportCount = (code.match(/from '@playwright\/test'|from "@playwright\/test"/g) ?? []).length;
    expect(testImportCount).toBe(1);
    expect(code).toMatch(/import\s*{\s*test,\s*expect\s*}\s*from\s*'@playwright\/test';/);
  });

  it("leaves a non-Mocha file (no describe()) completely untouched by this pass", () => {
    const source = "const driver = await new Builder().forBrowser('chrome').build();\nawait driver.get('https://x.com');\n";
    const { code, stats } = transform(source);
    expect(stats.fixturesConverted).toBe(0);
    expect(code).not.toContain("test.describe");
    expect(code).toContain("const driver = page;");
  });

  it("leaves a beforeEach/afterEach pair with non-browser-init setup untouched", () => {
    const source =
      "import { Builder, By } from 'selenium-webdriver';\n" +
      "describe('Suite', function () {\n" +
      "  let driver;\n" +
      "  let counter = 0;\n" +
      "  beforeEach(async function () {\n" +
      "    driver = await new Builder().forBrowser('chrome').build();\n" +
      "    counter += 1;\n" +
      "  });\n" +
      "  afterEach(async function () {\n" +
      "    await driver.quit();\n" +
      "  });\n" +
      "  it('does x', async function () {\n" +
      "    await driver.get('https://example.com');\n" +
      "  });\n" +
      "});\n";
    const { code } = transform(source);
    // describe() is still lifted (structural, always safe), but the beforeEach hook is kept
    // since it does more than pure browser init — deleting it would silently drop `counter += 1`.
    expect(code).toContain("test.describe('Suite', function () {");
    expect(code).toContain("beforeEach(async function () {");
    expect(code).toContain("counter += 1;");
  });

  it("lifts an identically-shaped Jest suite (describe/beforeEach/afterEach/test)", () => {
    const jestSuite =
      "import { Builder, By } from 'selenium-webdriver';\n" +
      "\n" +
      "describe('Login', function () {\n" +
      "  let driver;\n" +
      "\n" +
      "  beforeEach(async function () {\n" +
      "    driver = await new Builder().forBrowser('chrome').build();\n" +
      "  });\n" +
      "\n" +
      "  afterEach(async function () {\n" +
      "    await driver.quit();\n" +
      "  });\n" +
      "\n" +
      "  test('logs in', async function () {\n" +
      "    await driver.get('https://example.com');\n" +
      "    const username = await driver.findElement(By.name('username'));\n" +
      "    await username.sendKeys('testuser');\n" +
      "  });\n" +
      "});\n";
    const { code, stats } = transform(jestSuite);

    expect(code).toContain("test.describe('Login', function () {");
    expect(code).toContain("test('logs in', async function({ page }) {");
    expect(code).not.toContain("beforeEach");
    expect(code).not.toContain("afterEach");
    expect(stats.fixturesConverted).toBe(1);
  });

  it("does not delete a Mocha before()/after() suite-level hook even when it's pure browser init", () => {
    const source =
      "import { Builder, By } from 'selenium-webdriver';\n" +
      "describe('Suite', function () {\n" +
      "  let driver;\n" +
      "  before(async function () {\n" +
      "    driver = await new Builder().forBrowser('chrome').build();\n" +
      "  });\n" +
      "  after(async function () {\n" +
      "    await driver.quit();\n" +
      "  });\n" +
      "  it('does x', async function () {\n" +
      "    await driver.get('https://example.com');\n" +
      "  });\n" +
      "});\n";
    const { code, unconvertedPatterns } = transform(source);

    // Suite-level hooks share one driver across every test — Playwright's `page` fixture is
    // test-scoped and unavailable in `test.beforeAll`/`test.afterAll`, so these must survive,
    // but get flagged so the migration report surfaces them for manual follow-up.
    expect(code).toContain("before(async function () {");
    expect(code).toContain("const browser = await chromium.launch();");
    expect(code).toContain("after(async function () {");
    expect(code).toMatch(/\/\/ TODO: \[portwright\].*page fixture is test-scoped/);
    expect(unconvertedPatterns.filter((p) => p.patternType === "fixture_conversion")).toHaveLength(2);
  });

  it("does not delete a Jest beforeAll()/afterAll() suite-level hook even when it's pure browser init", () => {
    const source =
      "import { Builder, By } from 'selenium-webdriver';\n" +
      "describe('Suite', function () {\n" +
      "  let driver;\n" +
      "  beforeAll(async function () {\n" +
      "    driver = await new Builder().forBrowser('chrome').build();\n" +
      "  });\n" +
      "  afterAll(async function () {\n" +
      "    await driver.quit();\n" +
      "  });\n" +
      "  it('does x', async function () {\n" +
      "    await driver.get('https://example.com');\n" +
      "  });\n" +
      "});\n";
    const { code, unconvertedPatterns } = transform(source);

    expect(code).toContain("beforeAll(async function () {");
    expect(code).toContain("const browser = await chromium.launch();");
    expect(code).toContain("afterAll(async function () {");
    expect(unconvertedPatterns.filter((p) => p.patternType === "fixture_conversion")).toHaveLength(2);
  });

  it("flags (rather than silently skips) a beforeEach hook mixing browser-init with other setup", () => {
    const source =
      "import { Builder, By } from 'selenium-webdriver';\n" +
      "describe('Suite', function () {\n" +
      "  let driver;\n" +
      "  let counter = 0;\n" +
      "  beforeEach(async function () {\n" +
      "    driver = await new Builder().forBrowser('chrome').build();\n" +
      "    counter += 1;\n" +
      "  });\n" +
      "  afterEach(async function () {\n" +
      "    await driver.quit();\n" +
      "  });\n" +
      "  it('does x', async function () {\n" +
      "    await driver.get('https://example.com');\n" +
      "  });\n" +
      "});\n";
    const { code, unconvertedPatterns } = transform(source);

    // The hook survives untouched (still mixes real conversion output with the custom setup)
    // but is now flagged for manual follow-up instead of being silently left alone.
    expect(code).toContain("beforeEach(async function () {");
    expect(code).toContain("counter += 1;");
    expect(code).toMatch(/\/\/ TODO: \[portwright\].*mixes browser-init code/);
    const fixturePatterns = unconvertedPatterns.filter((p) => p.patternType === "fixture_conversion");
    expect(fixturePatterns).toHaveLength(1);
  });

  it("does not add a page fixture param to an it() body that never references page", () => {
    const source =
      "describe('Suite', function () {\n" +
      "  it('is a pure unit test', function () {\n" +
      "    expect(1 + 1).toBe(2);\n" +
      "  });\n" +
      "});\n";
    const { code, stats } = transform(source);
    // No browser-init call anywhere in this file, so the pass doesn't engage at all.
    expect(stats.fixturesConverted).toBe(0);
    expect(code).toContain("it('is a pure unit test', function () {");
  });

  describe("Page Object Model (this.driver)", () => {
    it("does NOT delete a beforeEach hook that only aliases this.driver — flags it instead", () => {
      // A `this.driver = page;` alias is deliberately excluded from isBrowserInitStatement's
      // deletable shapes (see its doc comment): resolveDriverReceiver never rewrites a
      // `this.driver` read to bare `page`, so every downstream `this.driver` reference still
      // depends on this assignment existing. Deleting the hook would strand those reads with
      // nothing ever setting the property — this test locks down that the hook survives.
      const source =
        "import { Builder, By } from 'selenium-webdriver';\n" +
        "describe('Login', function () {\n" +
        "  beforeEach(async function () {\n" +
        "    this.driver = await new Builder().forBrowser('chrome').build();\n" +
        "  });\n" +
        "  afterEach(async function () {\n" +
        "    await this.driver.quit();\n" +
        "  });\n" +
        "  it('logs in', async function () {\n" +
        "    await this.driver.get('https://example.com');\n" +
        "  });\n" +
        "});\n";
      const { code, unconvertedPatterns } = transform(source);

      expect(code).toContain("test.describe('Login', function () {");
      expect(code).toContain("beforeEach(async function () {");
      expect(code).toContain("this.driver = page;");
      expect(code).toContain("await this.driver.goto('https://example.com');");
      expect(code).toMatch(/\/\/ TODO: \[portwright\].*mixes browser-init code/);
      expect(unconvertedPatterns.filter((p) => p.patternType === "fixture_conversion")).toHaveLength(1);
    });

    it("flags (not silently skips) the dominant real POM shape: beforeEach constructing a page object alongside browser init", () => {
      // The most common real-world POM shape mixes the browser-init alias with page-object
      // construction in the same hook — this is the `MIXED_FIXTURE_HOOK_GUIDANCE` path, not a
      // clean lift. Locked down here so a future change to isBrowserInitStatement can't silently
      // start deleting hooks that also construct page objects.
      const source =
        "class LoginPage {\n" +
        "  constructor(driver) { this.driver = driver; }\n" +
        "  async login(user) { await this.driver.findElement(By.name('username')).sendKeys(user); }\n" +
        "}\n" +
        "describe('Login', function () {\n" +
        "  let loginPage;\n" +
        "  beforeEach(async function () {\n" +
        "    this.driver = await new Builder().forBrowser('chrome').build();\n" +
        "    loginPage = new LoginPage(this.driver);\n" +
        "  });\n" +
        "  it('logs in', async function () {\n" +
        "    await loginPage.login('testuser');\n" +
        "  });\n" +
        "});\n";
      const { code, unconvertedPatterns } = transform(source);

      // The Page Object's own method is still correctly converted, and correctly keeps
      // `this.driver` as its receiver rather than an out-of-scope bare `page` — this is the
      // scope-safety fix `resolveDriverReceiver` provides, verified end to end here.
      expect(code).toContain('this.driver.locator(\'[name="username"]\').fill(user)');
      expect(code).toContain("beforeEach(async function () {");
      expect(code).toMatch(/\/\/ TODO: \[portwright\].*mixes browser-init code/);
      expect(unconvertedPatterns.filter((p) => p.patternType === "fixture_conversion")).toHaveLength(1);
    });
  });

  it("lifts each of two independent describe suites in the same file correctly, including a nested one", () => {
    // Detection is per-node (any beforeEach/afterEach/it/test in the whole file), not scoped to
    // an immediate parent describe — this test locks down that nesting/sibling suites don't
    // interfere with each other's hook-purity checks.
    const source =
      "import { Builder, By } from 'selenium-webdriver';\n" +
      "describe('Outer', function () {\n" +
      "  let driver;\n" +
      "  beforeEach(async function () {\n" +
      "    driver = await new Builder().forBrowser('chrome').build();\n" +
      "  });\n" +
      "  afterEach(async function () {\n" +
      "    await driver.quit();\n" +
      "  });\n" +
      "  describe('Inner', function () {\n" +
      "    it('does inner things', async function () {\n" +
      "      await driver.get('https://inner.example.com');\n" +
      "    });\n" +
      "  });\n" +
      "  it('does outer things', async function () {\n" +
      "    await driver.get('https://outer.example.com');\n" +
      "  });\n" +
      "});\n";
    const { code, stats } = transform(source);

    expect(code).toContain("test.describe('Outer', function () {");
    expect(code).toContain("test.describe('Inner', function () {");
    expect(code).toContain("test('does inner things', async function({ page }) {");
    expect(code).toContain("test('does outer things', async function({ page }) {");
    expect(code).toContain("await page.goto('https://inner.example.com');");
    expect(code).toContain("await page.goto('https://outer.example.com');");
    expect(code).not.toContain("beforeEach");
    expect(code).not.toContain("afterEach");
    expect(stats.fixturesConverted).toBe(1);
  });
});
