"""
Utility functions for tests.
This file has no dependencies.
"""

from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


def wait_for_element(driver, locator, timeout=10):
    """Wait for element to be visible."""
    return WebDriverWait(driver, timeout).until(
        EC.visibility_of_element_located(locator)
    )


def wait_for_clickable(driver, locator, timeout=10):
    """Wait for element to be clickable."""
    return WebDriverWait(driver, timeout).until(EC.element_to_be_clickable(locator))
