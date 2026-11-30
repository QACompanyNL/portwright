"""
Unit tests for Robot Framework locator converter.
"""

import pytest

from portwright.rf_engine.locator_converter import (
    LocatorNotConverted,
    convert_browser_name,
    convert_selenium_locator,
)


class TestLocatorConverter:
    """Test Selenium → Browser library locator conversion."""

    def test_convert_id_locator(self):
        """Test id: prefix conversion."""
        assert convert_selenium_locator("id:username") == "id=username"
        assert convert_selenium_locator("id:submit-btn") == "id=submit-btn"

    def test_convert_name_locator(self):
        """Test name: prefix conversion to CSS attribute selector [name="..."]."""
        assert convert_selenium_locator("name:email") == '[name="email"]'
        assert convert_selenium_locator("name:password") == '[name="password"]'

    def test_convert_css_locator(self):
        """Test css: prefix conversion."""
        assert convert_selenium_locator("css:div.class") == "css=div.class"
        assert convert_selenium_locator("css:.container > p") == "css=.container > p"

    def test_convert_xpath_locator(self):
        """Test xpath: prefix conversion."""
        assert convert_selenium_locator("xpath://button") == "xpath=//button"
        assert (
            convert_selenium_locator("xpath://div[@id='content']")
            == "xpath=//div[@id='content']"
        )

    def test_convert_link_locator(self):
        """Test link: prefix conversion to text selector."""
        # links only, exact and case-sensitive, as Selenium's link text
        assert (
            convert_selenium_locator("link:Click here") == 'css=a:text-is("Click here")'
        )
        assert convert_selenium_locator("link:Submit") == 'css=a:text-is("Submit")'

    def test_convert_partial_link_locator(self):
        """Test partial link: prefix conversion."""
        # links only, substring and case-sensitive, as Selenium's partial link text
        assert (
            convert_selenium_locator("partial link:Click")
            == 'css=a:text-matches("Click")'
        )
        assert (
            convert_selenium_locator("partial link:More")
            == 'css=a:text-matches("More")'
        )

    def test_convert_class_locator(self):
        """Test class: prefix conversion."""
        assert convert_selenium_locator("class:btn-primary") == ".btn-primary"
        assert convert_selenium_locator("class:container") == ".container"

    def test_convert_tag_locator(self):
        """Test tag: prefix conversion."""
        assert convert_selenium_locator("tag:button") == "button"
        assert convert_selenium_locator("tag:div") == "div"

    def test_default_id_locator(self):
        """Test default conversion (no prefix → id)."""
        # SeleniumLibrary's default strategy: id or name
        assert convert_selenium_locator("submit_btn") == (
            "xpath=//*[(@id='submit_btn' or @name='submit_btn')]"
        )
        assert convert_selenium_locator("submit_btn", default_prefix="id") == (
            "id=submit_btn"
        )
        assert convert_selenium_locator("username-input") == (
            "xpath=//*[(@id='username-input' or @name='username-input')]"
        )

    def test_equals_sign_is_a_strategy_separator_too(self):
        """SeleniumLibrary takes ``strategy=value`` like ``strategy:value``."""
        assert convert_selenium_locator("id=button") == "id=button"
        assert convert_selenium_locator("xpath=//div") == "xpath=//div"

    def test_an_unknown_strategy_is_open(self):
        """SeleniumLibrary reads ``text="Click"`` as an id or name, or as a
        strategy the suite added: Browser library's text= would be a guess."""
        with pytest.raises(LocatorNotConverted):
            convert_selenium_locator('text="Click"')

    def test_with_variables(self):
        """Test locators with Robot Framework variables."""
        assert convert_selenium_locator("id:${ELEMENT_ID}") == "id=${ELEMENT_ID}"
        assert convert_selenium_locator("xpath:${XPATH_EXPR}") == "xpath=${XPATH_EXPR}"


class TestBrowserNameConverter:
    """Test browser name conversion."""

    def test_chrome_to_chromium(self):
        """Test chrome → chromium."""
        assert convert_browser_name("chrome") == "chromium"
        assert convert_browser_name("Chrome") == "chromium"
        assert convert_browser_name("CHROME") == "chromium"

    def test_firefox_unchanged(self):
        """Test firefox stays firefox."""
        assert convert_browser_name("firefox") == "firefox"
        assert convert_browser_name("Firefox") == "firefox"

    def test_edge_to_chromium(self):
        """Test edge → chromium."""
        assert convert_browser_name("edge") == "chromium"
        assert convert_browser_name("Edge") == "chromium"

    def test_safari_to_webkit(self):
        """Test safari → webkit."""
        assert convert_browser_name("safari") == "webkit"
        assert convert_browser_name("Safari") == "webkit"

    def test_unknown_browser(self):
        """Test unknown browser defaults to chromium."""
        assert convert_browser_name("opera") == "chromium"
        assert convert_browser_name("unknown") == "chromium"
        assert convert_browser_name("") == "chromium"
