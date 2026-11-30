"""Regression tests for transformer/pipeline state leaking across convert_code() calls.

A transformer instance is meant to be reusable across files (ConversionPipeline
holds one for its whole lifetime), so nothing from a prior conversion —
successful or failed — may bleed into the next one.
"""

import libcst as cst
import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer
from portwright.rf_engine import RobotFrameworkTransformer

pytestmark = pytest.mark.unit


class TestPythonTransformerStateIsolation:
    def test_stats_do_not_accumulate_across_calls(self):
        t = SeleniumToPlaywrightTransformer()
        src = 'from selenium import webdriver\ndriver = webdriver.Chrome()\ndriver.get("https://x.com")'
        t.convert_code(src)
        first = t.get_conversion_stats()
        t.convert_code(src)
        second = t.get_conversion_stats()
        assert first == second

    def test_selenium_import_flag_does_not_leak_to_next_file(self):
        t = SeleniumToPlaywrightTransformer()
        out_with_selenium = t.convert_code("from selenium import webdriver\nx = 1")
        assert "playwright" in out_with_selenium

        out_without_selenium = t.convert_code("x = 1")
        assert "playwright" not in out_without_selenium

    def test_unconverted_patterns_do_not_accumulate(self):
        t = SeleniumToPlaywrightTransformer()
        t.convert_code("driver.switch_to.frame('f')")
        assert len(t.get_unconverted_patterns()) == 1
        t.convert_code("driver.get('https://x.com')")
        assert len(t.get_unconverted_patterns()) == 0

    def test_parse_failure_raises_instead_of_returning_fake_success(self):
        t = SeleniumToPlaywrightTransformer()
        with pytest.raises(cst.ParserSyntaxError):
            t.convert_code("def f(:\n    pass")

    def test_state_resets_after_a_parse_failure(self):
        t = SeleniumToPlaywrightTransformer()
        t.convert_code("from selenium import webdriver\ndriver = webdriver.Chrome()")
        with pytest.raises(cst.ParserSyntaxError):
            t.convert_code("def f(:\n    pass")
        # A clean conversion after the failure must not see leftover state
        out = t.convert_code("x = 1")
        assert "playwright" not in out
        assert t.get_conversion_stats()["imports_converted"] == 0


class TestRobotFrameworkTransformerStateIsolation:
    RF_SRC = """*** Settings ***
Library    SeleniumLibrary

*** Test Cases ***
Test
    Open Browser    https://x.com    chrome
    Input Text    id:foo    bar
"""

    def test_stats_do_not_accumulate_across_calls(self):
        t = RobotFrameworkTransformer()
        t.convert_code(self.RF_SRC)
        first = t.get_conversion_stats()
        t.convert_code(self.RF_SRC)
        second = t.get_conversion_stats()
        assert first == second

    def test_unsupported_keywords_do_not_accumulate(self):
        t = RobotFrameworkTransformer()
        src_with_unsupported = """*** Settings ***
Library    SeleniumLibrary

*** Test Cases ***
Test
    Mouse Down    id:upload
"""
        t.convert_code(src_with_unsupported)
        assert len(t.get_unsupported_keywords()) == 1
        t.convert_code(self.RF_SRC)
        assert len(t.get_unsupported_keywords()) == 0
