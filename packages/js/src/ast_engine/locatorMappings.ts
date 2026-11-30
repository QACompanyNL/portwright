export const LOCATOR_STRATEGY_MAPPINGS: Record<string, string> = {
  id: "#{value}",
  name: '[name="{value}"]',
  className: ".{value}",
  tagName: "{value}",
  css: "{value}",
  xpath: "{value}",
  linkText: "text={value}",
  partialLinkText: "text*={value}",
};

export function convertByLocatorToPlaywrightSelector(strategy: string, value: string): string {
  const template = LOCATOR_STRATEGY_MAPPINGS[strategy];
  if (template === undefined) return value; // unknown strategy -> pass through raw value
  return template.replace("{value}", value);
}
