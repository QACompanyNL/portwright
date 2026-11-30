"""Tests for WebDriverWait(...).until(EC.condition(...)) conversion."""

import ast

import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer

pytestmark = pytest.mark.unit


def convert(src: str) -> str:
    t = SeleniumToPlaywrightTransformer()
    return t.convert_code(src)


def convert_with_patterns(src: str):
    t = SeleniumToPlaywrightTransformer()
    code = t.convert_code(src)
    return code, t.get_unconverted_patterns()


def assert_valid_python(code: str) -> None:
    ast.parse(code)


class TestWebDriverWait:
    def test_presence_of_element_located_becomes_locator(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

def f(driver):
    element = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "x")))
    element.click()
"""
        out = convert(src)
        assert "page.locator('#x')" in out
        assert "WebDriverWait" not in out
        assert "click()" in out
        assert_valid_python(out)

    def test_visibility_of_element_located_becomes_locator(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

def f(driver):
    el = WebDriverWait(driver, 10).until(EC.visibility_of_element_located((By.ID, "x")))
"""
        out = convert(src)
        assert "page.locator('#x')" in out
        assert_valid_python(out)

    def test_element_to_be_clickable_with_self_driver(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

class T:
    def f(self):
        el = WebDriverWait(self.driver, 10).until(EC.element_to_be_clickable((By.ID, "btn")))
        el.click()
"""
        out = convert(src)
        assert "self.page.locator('#btn')" in out
        assert_valid_python(out)

    def test_presence_of_all_elements_located_becomes_locator_all(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

def f(driver):
    els = WebDriverWait(driver, 10).until(EC.presence_of_all_elements_located((By.CSS_SELECTOR, ".item")))
"""
        out = convert(src)
        assert "page.locator('.item').all()" in out
        assert_valid_python(out)

    def test_invisibility_of_element_located_becomes_wait_for_hidden(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

def f(driver):
    WebDriverWait(driver, 10).until(EC.invisibility_of_element_located((By.ID, "spinner")))
"""
        out = convert(src)
        assert "page.locator('#spinner').wait_for(" in out
        assert '"hidden"' in out
        assert_valid_python(out)

    def test_until_not_presence_becomes_wait_for_detached(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

def f(driver):
    WebDriverWait(driver, 10).until_not(EC.presence_of_element_located((By.ID, "x")))
"""
        out = convert(src)
        assert "wait_for(" in out
        assert '"detached"' in out
        assert_valid_python(out)

    def test_unrecognized_condition_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

def f(driver):
    WebDriverWait(driver, 10).until(EC.title_contains("Dashboard"))
"""
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "title_contains" in out
        assert_valid_python(out)

    def test_unrecognized_condition_emits_unconverted_pattern(self):
        src = """
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

def f(driver):
    WebDriverWait(driver, 10).until(EC.alert_is_present())
"""
        _, patterns = convert_with_patterns(src)
        assert len(patterns) == 1
        assert patterns[0].pattern_type == "webdriverwait_condition"

    def test_assignment_usage_does_not_produce_broken_reference(self):
        # Primary bug this suite guards against: WebDriverWait/EC imports were
        # silently dropped while the .until() call itself stayed untouched,
        # producing a NameError at runtime with zero warning.
        src = """
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By

def f(driver):
    element = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "x")))
    element.click()
"""
        out = convert(src)
        assert "WebDriverWait" not in out
        assert "EC." not in out
        assert_valid_python(out)
