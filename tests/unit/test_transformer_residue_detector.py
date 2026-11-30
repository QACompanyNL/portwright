"""Regression tests for the post-conversion Selenium residue detector.

Not every dynamic pattern the AST engine can't confidently convert gets a
dedicated rule (star-unpacked locator tuples, plain `import selenium...`
statements). This is the safety net: after all other passes run, scan the
final tree for unambiguous signs that a statement still references
Selenium and flag it, so nothing passes through silently. Found via a
real-codebase validation run (OpenStack Horizon, 73 files) where these
exact two patterns converted with zero indication anything was wrong.
"""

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


class TestStarUnpackedFindElement:
    def test_star_unpacked_locator_gets_todo(self):
        src = """
class Page:
    def find(self, locator):
        return self.driver.find_element(*locator)
"""
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "find_element" in out

    def test_star_unpacked_locator_emits_unconverted_pattern(self):
        src = "self.driver.find_element(*self._spinner_locator)"
        _, patterns = convert_with_patterns(src)
        assert len(patterns) == 1
        assert patterns[0].pattern_type == "selenium_residue"

    def test_star_unpacked_find_elements_plural_also_caught(self):
        src = "driver.find_elements(*locator)"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_original_call_preserved_after_todo(self):
        src = "self.driver.find_element(*locator)"
        out = convert(src)
        assert "self.driver.find_element(*locator)" in out


class TestPlainImportSelenium:
    def test_plain_import_gets_todo(self):
        src = "import selenium.common.exceptions as Exceptions\nx = 1"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "selenium.common.exceptions" in out

    def test_plain_import_emits_unconverted_pattern(self):
        src = "import selenium.webdriver.support.ui as Support\nx = 1"
        _, patterns = convert_with_patterns(src)
        assert len(patterns) == 1
        assert patterns[0].pattern_type == "selenium_residue"

    def test_multiple_plain_imports_each_get_own_todo(self):
        src = (
            "import selenium.common.exceptions as Exceptions\n"
            "import selenium.webdriver.support.ui as Support\n"
        )
        out = convert(src)
        assert out.count("TODO: [portwright]") == 2

    def test_import_statement_preserved_after_todo(self):
        src = "import selenium.common.exceptions as Exceptions\n"
        out = convert(src)
        assert "import selenium.common.exceptions as Exceptions" in out

    def test_unrelated_plain_import_untouched(self):
        src = "import os\nimport sys\n"
        out = convert(src)
        assert "TODO" not in out


class TestBareBySelectorResidue:
    def test_by_stored_as_class_attribute_gets_todo(self):
        src = """
from selenium.webdriver.common.by import By

class Page:
    _locator = (By.ID, "foo")
"""
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "By.ID" in out


class TestAliasedSubmoduleImportResidue:
    """`from selenium.webdriver.common import by` used as `by.By.X`.

    `selenium.webdriver.common` isn't a key in IMPORT_MAPPINGS (only the
    deeper `selenium.webdriver.common.by` is), so ImportVisitor used to
    treat "not in the mapping table" the same as "known removable" and
    delete the import outright — leaving every `by.By.X` usage dangling
    with no import at all (a runtime NameError, invisible to both the
    conversion count and the old bare-Name-only `By.` residue check).
    Found via the OpenStack Horizon real-codebase validation.
    """

    def test_aliased_submodule_import_not_deleted(self):
        src = "from selenium.webdriver.common import by\nx = by.By.CSS_SELECTOR\n"
        out = convert(src)
        assert "from selenium.webdriver.common import by" in out

    def test_aliased_submodule_import_flagged_as_residue(self):
        src = "from selenium.webdriver.common import by\n"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_aliased_by_attribute_usage_flagged_as_residue(self):
        src = "x = by.By.CSS_SELECTOR\n"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "By.CSS_SELECTOR" in out

    def test_aliased_by_locator_tuple_flagged_as_residue(self):
        src = '_locator = (by.By.CSS_SELECTOR, "div.modal-header")\n'
        out = convert(src)
        assert "TODO: [portwright]" in out


class TestDriverReferenceSurvivesRename:
    """A `driver`/`self.driver` binding renamed to `page`/`self.page` by the
    browser-init split, but still read elsewhere as a plain value (passed to
    a constructor, reassigned to another name) — the page-object pattern.
    Every other pass only rewrites `driver.method()` call receivers, so this
    read is left pointing at nothing: a silent AttributeError/NameError,
    invisible to `status`/`unconverted` before this check existed.
    """

    def test_self_driver_passed_to_constructor_after_rename_flagged(self):
        src = """
from selenium import webdriver

class LoginPage:
    def __init__(self, driver):
        self.driver = driver

class T:
    def setup(self):
        self.driver = webdriver.Chrome()

    def test_login(self):
        page = LoginPage(self.driver)
"""
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "LoginPage(self.driver)" in out

    def test_bare_driver_passed_to_constructor_after_rename_flagged(self):
        src = """
from selenium import webdriver

driver = webdriver.Chrome()
page_obj = LoginPage(driver)
"""
        _, patterns = convert_with_patterns(src)
        residue = [p for p in patterns if p.pattern_type == "selenium_residue"]
        assert len(residue) == 1

    def test_driver_reassigned_to_another_name_after_rename_flagged(self):
        src = """
from selenium import webdriver

driver = webdriver.Chrome()
d = driver
"""
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_no_false_positive_without_any_browser_init_rename(self):
        """The same `driver`-as-constructor-arg shape is completely normal
        Selenium code (WebDriverWait, ActionChains, page objects receiving
        an already-live driver) when the file never converted a browser
        init — must not be flagged just because the identifier is "driver"."""
        src = """
from selenium.webdriver.support.ui import WebDriverWait

def f(driver):
    WebDriverWait(driver, 10).until(lambda d: True)
"""
        _, patterns = convert_with_patterns(src)
        residue = [p for p in patterns if p.pattern_type == "selenium_residue"]
        assert residue == []


class TestNoFalsePositives:
    def test_clean_find_element_conversion_has_no_residue_todo(self):
        src = """
from selenium.webdriver.common.by import By
driver.find_element(By.ID, "x")
"""
        out = convert(src)
        assert "TODO: [portwright] Unconverted Selenium reference" not in out

    def test_clean_conversion_emits_no_residue_patterns(self):
        src = """
from selenium.webdriver.common.by import By
driver.find_element(By.ID, "x")
"""
        _, patterns = convert_with_patterns(src)
        residue = [p for p in patterns if p.pattern_type == "selenium_residue"]
        assert residue == []

    def test_ordinary_code_untouched(self):
        src = "x = 1\ny = compute(x)\n"
        out = convert(src)
        assert "TODO" not in out
