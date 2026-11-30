"""
Import mappings for Selenium to Playwright conversion.

Defines the mapping from Selenium imports to their Playwright equivalents.
"""

# Selenium → Playwright import mappings
IMPORT_MAPPINGS = {
    # Main webdriver imports
    "selenium.webdriver": "playwright.sync_api",
    "selenium": None,  # Remove top-level selenium imports
    # Specific selenium modules to playwright equivalents
    "selenium.webdriver.common.by": None,  # By locators become page.locator() calls
    "selenium.webdriver.common.keys": "playwright.sync_api",  # Keys become keyboard actions
    "selenium.webdriver.support.ui": None,  # WebDriverWait becomes auto-waiting
    "selenium.webdriver.support": None,  # Expected conditions become auto-waiting
    "selenium.webdriver.common.action_chains": "playwright.sync_api",  # Actions become page/mouse actions
    "selenium.webdriver.chrome.options": None,  # Options become launch() parameters
    "selenium.webdriver.chrome.service": None,  # Service not needed in Playwright
    "selenium.webdriver.firefox.options": None,  # Options become launch() parameters
    "selenium.webdriver.firefox.service": None,  # Service not needed in Playwright
    "selenium.common.exceptions": "playwright.sync_api",  # Exception mappings
}

# Selenium exception classes → nearest Playwright equivalent.
# Playwright collapses most Selenium exception granularity into two types:
# TimeoutError (element never satisfied a wait condition) and the generic Error.
SELENIUM_EXCEPTION_MAPPINGS: dict[str, str] = {
    "NoSuchElementException": "TimeoutError",
    "TimeoutException": "TimeoutError",
    "ElementNotInteractableException": "Error",
    "ElementClickInterceptedException": "Error",
    "StaleElementReferenceException": "Error",
    "InvalidElementStateException": "Error",
    "WebDriverException": "Error",
    "NoAlertPresentException": "Error",
    "UnexpectedAlertPresentException": "Error",
    "NoSuchWindowException": "Error",
    "NoSuchFrameException": "Error",
    "InvalidSelectorException": "Error",
    "MoveTargetOutOfBoundsException": "Error",
}

# Specific import names to convert or remove
IMPORT_NAME_MAPPINGS = {
    # From selenium.webdriver
    "webdriver": "sync_playwright",
    # From selenium.webdriver.common.by
    "By": None,  # Remove - locators become strings
    # From selenium.webdriver.common.keys
    "Keys": "Keyboard",  # Maps to keyboard actions
    # From selenium.webdriver.support.ui
    "WebDriverWait": None,  # Remove - Playwright auto-waits
    "Select": None,  # Will need custom handling
    # From selenium.webdriver.support
    "expected_conditions": None,  # Remove - auto-waiting
    # From selenium.webdriver.common.action_chains
    "ActionChains": None,  # Remove - becomes page.mouse, page.keyboard
    # Browser-specific classes (all become sync_playwright)
    "Chrome": "sync_playwright",
    "Firefox": "sync_playwright",
    "Safari": "sync_playwright",
    "Edge": "sync_playwright",
}

# Standard Playwright imports to add
PLAYWRIGHT_IMPORTS_TO_ADD = [
    "from playwright.sync_api import sync_playwright, expect",
]


def get_playwright_module_for_selenium_module(selenium_module: str) -> str | None:
    """
    Get the Playwright module equivalent for a Selenium module.

    Args:
        selenium_module: The selenium module name (e.g., "selenium.webdriver")

    Returns:
        Playwright module name or None if should be removed
    """
    return IMPORT_MAPPINGS.get(selenium_module)


def is_mapped_selenium_module(selenium_module: str) -> bool:
    """
    Check whether a Selenium module is known to IMPORT_MAPPINGS.

    Distinguishes "known module that should be removed" (mapped to None)
    from "module we've never seen" (not a key at all) — both look like
    `None` through a plain `.get()`, but only the former is safe to delete
    outright.
    """
    return selenium_module in IMPORT_MAPPINGS


def get_playwright_name_for_selenium_name(selenium_name: str) -> str | None:
    """
    Get the Playwright import name equivalent for a Selenium import name.

    Args:
        selenium_name: The selenium import name (e.g., "webdriver", "By")

    Returns:
        Playwright import name or None if should be removed
    """
    if selenium_name in SELENIUM_EXCEPTION_MAPPINGS:
        return SELENIUM_EXCEPTION_MAPPINGS[selenium_name]
    return IMPORT_NAME_MAPPINGS.get(selenium_name)
