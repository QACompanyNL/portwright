export const SWITCH_TO_GUIDANCE: Record<string, string> = {
  frame: "Use page.frameLocator(selector) to work inside frames. See: https://playwright.dev/docs/frames",
  window:
    "Use context.pages() to access other tabs/windows, or page.waitForEvent('popup'). See: https://playwright.dev/docs/pages",
  alert:
    "Use page.on('dialog', handler) or page.waitForEvent('dialog') for alert/confirm/prompt. See: https://playwright.dev/docs/dialogs",
};

export const COOKIE_GUIDANCE: Record<string, string> = {
  addCookie: "Use context.addCookies([{...}]) — note key names differ from Selenium.",
  getCookies: "Use context.cookies() to retrieve all cookies.",
  getCookie: "Use context.cookies() and filter by name.",
  deleteAllCookies: "Use context.clearCookies() to delete all cookies.",
  deleteCookie: "Use context.clearCookies({ name: ... }) to delete a specific cookie.",
};

export const KEY_GUIDANCE =
  "This Key.* constant has no entry in keyMappings.ts's SELENIUM_KEYS_TO_PLAYWRIGHT table (recognized " +
  "keys are converted automatically to locator.press(...)) — check Playwright's key name list and convert manually.";

export const SELECT_QUERY_GUIDANCE =
  "Playwright's Locator has no equivalent to enumerate <option> elements or read the current selection " +
  "directly. Use locator.locator('option').allTextContents()/allInnerTexts(), or read the <select>'s " +
  "value/selectedOptions via locator.evaluate(el => ...) instead.";

export const WAIT_GUIDANCE =
  "Playwright auto-waits on locator actions; consider expect(locator).toBeVisible()/toHaveText(), " +
  "or page.waitForFunction() for custom conditions.";

export const EXECUTE_SCRIPT_GUIDANCE =
  "Use page.evaluate(() => ...) for executeScript, or page.evaluate with a Promise for executeAsyncScript. " +
  "See: https://playwright.dev/docs/evaluating";

export const SELECT_GUIDANCE =
  "Use locator.selectOption({ value | label | index }) — replace the whole selection each call.";

export const ACTIONS_GUIDANCE =
  "Use page.mouse / page.keyboard for low-level input, or locator.hover()/locator.dragTo() for element interactions. " +
  "See: https://playwright.dev/docs/input";

export const WINDOW_HANDLE_GUIDANCE =
  "Use context.pages() to enumerate open tabs, or page directly to refer to the current one. " +
  "See: https://playwright.dev/docs/pages";

export const COMPLEX_BROWSER_INIT_GUIDANCE =
  "This Builder() chain configures more than the browser type (e.g. a custom driver service, binary path, " +
  "or browser options/arguments) — portwright only auto-converts a bare .forBrowser(x).build() call. Port these " +
  "settings manually to chromium.launch({ headless, args, executablePath, ... }). " +
  "See: https://playwright.dev/docs/api/class-browsertype#browser-type-launch";

export const WINDOW_SIZE_GUIDANCE =
  "Use browser.newContext({ viewport: {...} }) at launch time, or page.setViewportSize(). " +
  "Playwright has no direct maximize/minimize/fullscreen equivalent.";

export const SUITE_LEVEL_FIXTURE_GUIDANCE =
  "This before/beforeAll/after/afterAll hook shares one browser/driver across every test in the suite, but " +
  "Playwright's page fixture is test-scoped — it isn't available in test.beforeAll/test.afterAll. portwright " +
  "left this hook as manual library-mode setup rather than silently dropping the shared driver. If tests don't " +
  "need isolation, hoist a browser-only fixture with test.beforeAll(async ({ browser }) => ...) and open a page " +
  "per test instead; otherwise move the setup into beforeEach/afterEach. " +
  "See: https://playwright.dev/docs/test-fixtures";

export const MIXED_FIXTURE_HOOK_GUIDANCE =
  "This beforeEach hook mixes browser-init code with other custom setup, so portwright left it as manual " +
  "library-mode code rather than guessing which statements are safe to drop. Move the custom setup into " +
  "test.beforeEach(async ({ page }) => { ... }) — the page fixture replaces the browser-init statements here. " +
  "See: https://playwright.dev/docs/test-fixtures";
