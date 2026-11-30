"""
Form test that depends on both base test and utils.
"""

import utils
from base.base_test import BaseTest
from selenium.webdriver.common.by import By


class TestForms(BaseTest):
    """Test form functionality."""

    def test_contact_form(self):
        """Test contact form submission."""
        self.driver.get("https://example.com/contact")

        # Use utility to wait for form
        form = utils.wait_for_element(self.driver, (By.ID, "contact-form"))
        assert form.is_displayed()

        # Fill form fields
        name = self.driver.find_element(By.NAME, "name")
        name.send_keys("John Doe")

        email = self.driver.find_element(By.NAME, "email")
        email.send_keys("john@example.com")

        message = self.driver.find_element(By.NAME, "message")
        message.send_keys("Test message")

        # Wait for submit button and click
        submit = utils.wait_for_clickable(
            self.driver, (By.CSS_SELECTOR, "button[type='submit']")
        )
        submit.click()

        # Verify success message
        success = utils.wait_for_element(self.driver, (By.CLASS_NAME, "success"))
        assert "Thank you" in success.text

    def test_search_form(self):
        """Test search functionality."""
        self.driver.get("https://example.com/search")

        search_box = self.driver.find_element(By.NAME, "q")
        search_box.send_keys("selenium")

        search_btn = self.driver.find_element(By.ID, "search-button")
        search_btn.click()

        results = utils.wait_for_element(self.driver, (By.CLASS_NAME, "results"))
        assert results.is_displayed()
