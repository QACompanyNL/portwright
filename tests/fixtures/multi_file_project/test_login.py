"""
Login test that depends on base test class.
"""

from base.base_test import BaseTest
from selenium.webdriver.common.by import By


class TestLogin(BaseTest):
    """Test login functionality."""

    def test_login_success(self):
        """Test successful login."""
        self.driver.get("https://example.com/login")

        # Find and fill username
        username = self.driver.find_element(By.ID, "username")
        username.send_keys("testuser")

        # Find and fill password
        password = self.driver.find_element(By.ID, "password")
        password.send_keys("password123")

        # Click login button
        login_btn = self.driver.find_element(By.ID, "login")
        login_btn.click()

        # Verify success
        welcome = self.driver.find_element(By.CLASS_NAME, "welcome")
        assert "Welcome" in welcome.text

    def test_login_failure(self):
        """Test login with invalid credentials."""
        self.driver.get("https://example.com/login")

        username = self.driver.find_element(By.ID, "username")
        username.send_keys("invalid")

        password = self.driver.find_element(By.ID, "password")
        password.send_keys("wrong")

        login_btn = self.driver.find_element(By.ID, "login")
        login_btn.click()

        error = self.driver.find_element(By.CLASS_NAME, "error")
        assert "Invalid credentials" in error.text
