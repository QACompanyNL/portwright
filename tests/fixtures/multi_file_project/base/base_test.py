"""
Base test class with Selenium setup.
This file has no dependencies and should be converted first.
"""

from selenium import webdriver
from selenium.webdriver.common.by import By


class BaseTest:
    """Base test class with shared setup."""

    def setup_method(self):
        """Setup browser before each test."""
        self.driver = webdriver.Chrome()
        self.driver.implicitly_wait(10)

    def teardown_method(self):
        """Cleanup after each test."""
        self.driver.quit()

    def get_element(self, locator, value):
        """Helper method to get element."""
        if locator == "id":
            return self.driver.find_element(By.ID, value)
        elif locator == "name":
            return self.driver.find_element(By.NAME, value)
        else:
            return self.driver.find_element(By.CSS_SELECTOR, value)
