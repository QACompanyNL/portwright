"""
Locator mappings for Selenium to Playwright conversion.

Defines the mapping from Selenium locator patterns to their Playwright equivalents.
"""

# Selenium By locator strategies → Playwright selector strategies
LOCATOR_STRATEGY_MAPPINGS = {
    # Direct mappings that just change the locator syntax
    "By.ID": "#{value}",  # By.ID, "username" → "#username"
    "By.NAME": '[name="{value}"]',  # By.NAME, "custname" → "[name=\"custname\"]"
    "By.CLASS_NAME": ".{value}",  # By.CLASS_NAME, "btn" → ".btn"
    "By.TAG_NAME": "{value}",  # By.TAG_NAME, "input" → "input"
    "By.CSS_SELECTOR": "{value}",  # By.CSS_SELECTOR, "form" → "form" (direct pass-through)
    "By.XPATH": "{value}",  # By.XPATH, "//div" → "//div" (direct pass-through)
    # More complex mappings that need special handling
    "By.LINK_TEXT": "text={value}",  # By.LINK_TEXT, "Click me" → "text=Click me"
    "By.PARTIAL_LINK_TEXT": "text*={value}",  # By.PARTIAL_LINK_TEXT, "Click" → "text*=Click"
}

# Selenium element methods → Playwright locator methods
ELEMENT_METHOD_MAPPINGS = {
    # Text interaction
    "send_keys": "fill",  # element.send_keys("text") → locator.fill("text")
    "clear": "clear",  # element.clear() → locator.clear()
    # Clicks and interactions
    "click": "click",  # element.click() → locator.click()
    "submit": "click",  # element.submit() → locator.click() (forms)
    # Property access (these become locator properties)
    # element.text → locator.inner_text(): rendered text, as Selenium returns it
    # (text_content() would include hidden text and may be None)
    "text": "inner_text",
    "get_attribute": "get_attribute",  # element.get_attribute("value") → locator.get_attribute("value")
    "is_displayed": "is_visible",  # element.is_displayed() → locator.is_visible()
    "is_enabled": "is_enabled",  # element.is_enabled() → locator.is_enabled()
    "is_selected": "is_checked",  # element.is_selected() → locator.is_checked()
    # Size and location (less commonly used)
    "size": "bounding_box",  # element.size → locator.bounding_box()
    "location": "bounding_box",  # element.location → locator.bounding_box()
}

#: Selenium element *properties* whose Playwright counterpart is a method:
#: ``element.text`` → ``locator.inner_text()``, never a bare ``inner_text``
#: (a bound method, which an assertion would then compare against).
ELEMENT_PROPERTIES_REQUIRING_CALLS = frozenset({"text", "size", "location"})

# Driver methods that become page methods
DRIVER_METHOD_MAPPINGS = {
    # Navigation
    "get": "goto",  # driver.get(url) → page.goto(url)
    "back": "go_back",  # driver.back() → page.go_back()
    "forward": "go_forward",  # driver.forward() → page.go_forward()
    "refresh": "reload",  # driver.refresh() → page.reload()
    # Page properties
    "current_url": "url",  # driver.current_url → page.url
    "title": "title",  # driver.title → page.title()
    "page_source": "content",  # driver.page_source → page.content()
    # Finding elements (these become page.locator())
    "find_element": "locator",  # driver.find_element(By.ID, "x") → page.locator("#x")
    "find_elements": "locator",  # driver.find_elements(By.ID, "x") → page.locator("#x").all()
    # Window/browser management
    "maximize_window": None,  # Remove - Playwright handles this differently
    "minimize_window": None,  # Remove - rarely needed
    "quit": None,  # Remove - auto-cleanup in Playwright
    "close": None,  # Remove - auto-cleanup in Playwright
}

# Methods that should be removed/cleaned up
METHODS_TO_REMOVE = {
    "implicitly_wait",  # Remove - Playwright auto-waits
    "explicitly_wait",  # Remove - Playwright auto-waits
    "maximize_window",  # Remove - not needed
    "quit",  # Remove - auto-cleanup
    "close",  # Remove - auto-cleanup
}

# Playwright properties that require method calls (not direct property access)
# In Selenium these are properties, but in Playwright they're methods
PLAYWRIGHT_PROPERTIES_REQUIRING_CALLS = {
    "title",  # page.title() not page.title
    "content",  # page.content() not page.content
}

# Playwright properties that are actual properties (no method call needed)
PLAYWRIGHT_ACTUAL_PROPERTIES = {
    "url",  # page.url is a property in Playwright
}


def convert_by_locator_to_playwright_selector(
    by_strategy: str, locator_value: str
) -> str:
    """
    Convert a Selenium By locator to a Playwright selector string.

    Args:
        by_strategy: The By strategy (e.g., "By.ID", "By.NAME")
        locator_value: The locator value (e.g., "username", "custname")

    Returns:
        Playwright selector string (e.g., "#username", "[name=\"custname\"]")
    """
    template = LOCATOR_STRATEGY_MAPPINGS.get(by_strategy)
    if template is None:
        # Fallback for unknown strategies
        return locator_value

    return template.format(value=locator_value)


def get_playwright_method_for_selenium_method(
    selenium_method: str, context: str = "element"
) -> str | None:
    """
    Get the Playwright method equivalent for a Selenium method.

    Args:
        selenium_method: The Selenium method name
        context: The context - "element", "driver", etc.

    Returns:
        Playwright method name or None if should be removed
    """
    if context == "element":
        return ELEMENT_METHOD_MAPPINGS.get(selenium_method)
    elif context == "driver":
        return DRIVER_METHOD_MAPPINGS.get(selenium_method)
    else:
        return None


def should_remove_method(method_name: str) -> bool:
    """Check if a method should be completely removed."""
    return method_name in METHODS_TO_REMOVE


def requires_method_call(property_name: str) -> bool:
    """
    Check if a Playwright property requires a method call.

    In Selenium, properties like title and page_source are accessed directly.
    In Playwright, some of these are methods that need to be called.

    Args:
        property_name: The Playwright property name (e.g., "title", "content", "url")

    Returns:
        True if the property requires () to be called as a method
    """
    return property_name in PLAYWRIGHT_PROPERTIES_REQUIRING_CALLS
