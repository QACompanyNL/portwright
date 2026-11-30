export const ELEMENT_METHOD_MAPPINGS: Record<string, string> = {
  sendKeys: "fill",
  clear: "clear",
  click: "click",
  submit: "click",
  getText: "innerText", // rendered text, as Selenium returns it; textContent includes hidden text and may be null
  getAttribute: "getAttribute", // "value" arg special-cased in the transformer -> inputValue()
  isDisplayed: "isVisible",
  isEnabled: "isEnabled",
  isSelected: "isChecked",
};
