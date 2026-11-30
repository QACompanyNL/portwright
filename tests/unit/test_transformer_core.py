"""Core Python Selenium → Playwright transformer tests: locators, actions, navigation, browser setup."""

import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer

pytestmark = pytest.mark.unit


def _t(src: str) -> str:
    return SeleniumToPlaywrightTransformer().convert_code(src)


# ── Locators ──────────────────────────────────────────────────────────────────


def test_find_element_by_id_becomes_locator():
    src = """
from selenium.webdriver.common.by import By

class Test:
    def test_it(self):
        self.driver.find_element(By.ID, "username")
"""
    out = _t(src)
    assert "locator('#username')" in out or 'locator("#username")' in out
    assert "playwright" in out


def test_find_elements_becomes_locator_all():
    src = """
from selenium.webdriver.common.by import By

def f():
    els = driver.find_elements(By.CSS_SELECTOR, "div.item")
"""
    out = _t(src)
    assert ".all(" in out or ".all()" in out


def test_xpath_with_single_quote_uses_double_quotes():
    src = """
from selenium.webdriver.common.by import By

def f():
    driver.find_element(By.XPATH, "//div[@id='test']")
"""
    out = _t(src)
    assert 'locator("' in out or 'page.locator("' in out
    assert "@id='test'" in out


# ── Element actions ───────────────────────────────────────────────────────────


def test_send_keys_becomes_fill():
    src = """
from selenium.webdriver.common.by import By

class Test:
    def test_it(self):
        element = self.driver.find_element(By.NAME, "custname")
        element.send_keys("hello world")
"""
    out = _t(src)
    assert "locator('[name=\"custname\"]')" in out
    assert ".fill(" in out


def test_get_attribute_value_becomes_input_value():
    src = """
from selenium.webdriver.common.by import By

class Test:
    def test_it(self):
        el = self.driver.find_element(By.ID, "email")
        value = el.get_attribute("value")
"""
    out = _t(src)
    assert "input_value(" in out


def test_clear_and_click():
    src = """
from selenium.webdriver.common.by import By

def f():
    el = driver.find_element(By.TAG_NAME, "button")
    el.clear()
    el.click()
"""
    out = _t(src)
    assert ".clear(" in out
    assert ".click(" in out


# ── Driver / navigation ───────────────────────────────────────────────────────


def test_driver_get_and_properties():
    src = """
from selenium import webdriver

class T:
    def run(self):
        self.driver.get("https://example.com")
        u = self.driver.current_url
        t = self.driver.title
        s = self.driver.page_source
"""
    out = _t(src)
    assert "goto(" in out or "page.goto" in out
    assert "page.url" in out
    assert "title()" in out
    assert "content()" in out or "content(" in out


# ── Browser setup ─────────────────────────────────────────────────────────────


def test_chrome_instantiation_becomes_playwright_new_page():
    src = """
from selenium import webdriver

class Test:
    def setup(self):
        self.driver = webdriver.Chrome()
"""
    out = _t(src)
    assert "sync_playwright" in out
    assert ".new_page(" in out or ".new_page()" in out


def test_firefox_instantiation_uses_firefox_browser():
    src = """
from selenium import webdriver

def setup():
    driver = webdriver.Firefox()
"""
    out = _t(src)
    assert "sync_playwright" in out
    assert "firefox" in out
    assert ".new_page(" in out or ".new_page()" in out


def test_bare_driver_assignment_renames_binding_to_page():
    """Regression test: a bare `driver = webdriver.Chrome()` (no `self.`, no
    `with`) must rename the binding itself to `page`, not just the calls
    that use it. Every other call gets rewritten `driver.method()` ->
    `page.method()` unconditionally, so leaving the assignment as `driver =`
    left `page` referenced but never defined — a silent NameError at
    runtime despite the tool reporting `status: success`."""
    src = """
from selenium import webdriver

driver = webdriver.Chrome()
driver.get("https://example.com")
driver.quit()
"""
    out = _t(src)
    assert "driver" not in out
    assert "playwright = sync_playwright().start()" in out
    assert "browser = playwright.chromium.launch(headless=True)" in out
    assert "page = browser.new_page()" in out
    assert "page.goto(" in out


def test_self_driver_firefox_instantiation_uses_firefox_browser():
    """Regression test: the self.driver browser-init split previously
    hardcoded "chromium" regardless of the actual Selenium browser class —
    masked because no existing test paired self.driver with a non-Chrome
    browser."""
    src = """
from selenium import webdriver

class Test:
    def setup(self):
        self.driver = webdriver.Firefox()
"""
    out = _t(src)
    assert "self.playwright.firefox.launch" in out
    assert "chromium" not in out


# ── Element properties and import placement ──────────────────────────────────


def test_element_text_becomes_an_inner_text_call():
    """`.text` is a property in Selenium and a method in Playwright: a bare
    `inner_text` would be a bound method, and `"x" in <method>` a TypeError."""
    src = """
from selenium.webdriver.common.by import By

def f():
    el = driver.find_element(By.ID, "welcome")
    assert "Welcome" in el.text
    name = el.text.strip()
"""
    out = _t(src)
    assert 'assert "Welcome" in el.inner_text()\n' in out
    assert "name = el.inner_text().strip()\n" in out
    assert "text_content" not in out


@pytest.mark.parametrize("prop", ["size", "location"])
def test_size_and_location_become_bounding_box_calls(prop: str):
    src = f"""
from selenium.webdriver.common.by import By

def f():
    el = driver.find_element(By.ID, "box")
    w = el.{prop}["x"]
"""
    assert 'w = el.bounding_box()["x"]\n' in _t(src)


def test_element_methods_are_not_called_twice():
    src = """
from selenium.webdriver.common.by import By

def f():
    el = driver.find_element(By.ID, "go")
    el.click()
    shown = el.is_displayed()
"""
    out = _t(src)
    assert "el.click()\n" in out
    assert "shown = el.is_visible()\n" in out
    assert "()()" not in out


def test_playwright_import_goes_after_the_module_docstring():
    src = '''"""Login tests."""

from selenium import webdriver

def f():
    driver = webdriver.Chrome()
'''
    out = _t(src)
    assert out.startswith('"""Login tests."""\n\nfrom playwright.sync_api import')


def test_playwright_import_goes_after_future_imports():
    src = '''"""Docs."""
from __future__ import annotations

from selenium import webdriver

def f():
    driver = webdriver.Chrome()
'''
    out = _t(src)
    lines = out.splitlines()
    assert lines[0] == '"""Docs."""'
    assert lines.index("from __future__ import annotations") < next(
        i for i, line in enumerate(lines) if line.startswith("from playwright")
    )
    compile(out, "<converted>", "exec")


def test_playwright_import_stays_first_without_a_docstring():
    src = """from selenium import webdriver

def f():
    driver = webdriver.Chrome()
"""
    assert _t(src).startswith("from playwright.sync_api import")
