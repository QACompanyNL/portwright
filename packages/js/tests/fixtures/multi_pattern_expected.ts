import { chromium } from "playwright";
import { Key } from "selenium-webdriver";

async function run() {
  const browser = await chromium.launch();
  // TODO: [portwright] portwright converted this to Playwright's library-mode API. If you're using the Playwright test runner, @playwright/test fixtures (browser/page as test args) are a cleaner fit — deferred to a future pass.
  const page = await browser.newPage();
  const driver = page;
  await page.goto("https://example.com");
  const title = await page.title();
  const elem = await page.locator('#username');
  await elem.fill("hello");
  await elem.click();
  const allLinks = await page.locator('.link').all();
  // TODO: [portwright] Use page.frameLocator(selector) to work inside frames. See: https://playwright.dev/docs/frames
  await driver.switchTo().frame("myframe");
  // TODO: [portwright] Use context.addCookies([{...}]) — note key names differ from Selenium.
  await driver.manage().addCookie({ name: "a", value: "b" });
  // TODO: [portwright] This Key.* constant has no entry in keyMappings.ts's SELENIUM_KEYS_TO_PLAYWRIGHT table (recognized keys are converted automatically to locator.press(...)) — check Playwright's key name list and convert manually.
  await elem.sendKeys(Key.PAUSE);
}

run();
