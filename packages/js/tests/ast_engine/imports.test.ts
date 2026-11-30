import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("import rewriting", () => {
  it("removes an ESM selenium-webdriver import and adds the playwright launcher import", () => {
    const { code, stats } = transform(
      "import { Builder, By } from 'selenium-webdriver';\n" +
        "const driver = await new Builder().forBrowser('chrome').build();\n"
    );
    expect(code).not.toContain("selenium-webdriver");
    expect(code).toContain('import { chromium } from "playwright";');
    expect(stats.importsConverted).toBe(2);
  });

  it("removes a CJS require() of selenium-webdriver and adds the playwright launcher import", () => {
    const { code } = transform(
      "const { Builder, By } = require('selenium-webdriver');\n" +
        "const driver = await new Builder().forBrowser('chrome').build();\n"
    );
    expect(code).not.toContain("selenium-webdriver");
    expect(code).toContain('import { chromium } from "playwright";');
  });

  it("leaves a still-referenced import alone instead of stripping it, and adds no playwright import", () => {
    // `By.id('a')` here is a raw reference, not inside findElement(...) — nothing converts it away,
    // so the import must stay intact rather than being deleted just because no browser-init fired.
    const { code, stats } = transform("import { By } from 'selenium-webdriver';\nconst x = By.id('a');\n");
    expect(code).toContain("import { By } from 'selenium-webdriver';");
    expect(code).not.toContain("playwright");
    expect(stats.importsConverted).toBe(0);
  });

  it("narrows the import instead of deleting it when a TODO'd usage still needs a name", () => {
    // Regression test: sendKeys(Key.PAUSE) is intentionally left as a `key_constant` TODO
    // (PAUSE has no entry in SELENIUM_KEYS_TO_PLAYWRIGHT), so `Key` must survive in the
    // import even though Builder/By get fully consumed by real conversions.
    const { code, stats } = transform(
      "import { Builder, By, Key } from 'selenium-webdriver';\n" +
        "const driver = await new Builder().forBrowser('chrome').build();\n" +
        "const elem = await driver.findElement(By.id('a'));\n" +
        "await elem.sendKeys(Key.PAUSE);\n"
    );
    expect(code).toContain("import { Key } from 'selenium-webdriver';");
    expect(code).not.toContain("Builder");
    expect(code).not.toContain("By");
    expect(code).toContain("Key.PAUSE");
    expect(stats.importsConverted).toBe(2);
  });

  it("does not touch unrelated imports", () => {
    const { code } = transform("import { foo } from 'some-other-package';\n");
    expect(code).toContain("import { foo } from 'some-other-package';");
  });
});
