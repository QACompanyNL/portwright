export const DRIVER_METHOD_MAPPINGS: Record<string, string> = {
  get: "goto",
  getTitle: "title",
  getCurrentUrl: "url", // async -> sync: the transformer drops the enclosing `await`
};

export const NAVIGATE_METHOD_MAPPINGS: Record<string, string> = {
  back: "goBack",
  forward: "goForward",
  refresh: "reload",
};

export const REMOVED_DRIVER_METHODS = new Set(["quit", "close"]);

export type PlaywrightBrowserType = "chromium" | "firefox" | "webkit";

export const BROWSER_TYPE_FOR_SELENIUM_BROWSER: Record<string, PlaywrightBrowserType> = {
  chrome: "chromium",
  firefox: "firefox",
  safari: "webkit",
  MicrosoftEdge: "chromium",
  edge: "chromium",
};
