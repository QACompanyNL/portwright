"""Regression tests for the driver-method receiver check.

Driver-level names (get, close, back, refresh, forward, execute_script,
title, current_url, page_source, save_screenshot, ...) collide with common
method/attribute names on unrelated objects (dict.get(), file.close(),
config.title, ...). Without a receiver check, CallVisitor/AttributeVisitor
would silently rewrite any of these into Playwright calls regardless of
what they're actually called on — confidently wrong output, discovered via
a real-codebase validation run (OpenStack Horizon) where `conf.get('selenium',
None)` became `page.goto('selenium', None)`.
"""

import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer

pytestmark = pytest.mark.unit


def convert(src: str) -> str:
    t = SeleniumToPlaywrightTransformer()
    return t.convert_code(src)


class TestUnrelatedGetNotRewritten:
    def test_dict_get_untouched(self):
        src = "if conf.get('selenium', None) is not None: pass"
        out = convert(src)
        assert "conf.get('selenium', None)" in out
        assert "page.goto" not in out

    def test_os_environ_get_untouched(self):
        src = "FLAG = os.environ.get('SELENIUM_HEADLESS', False)"
        out = convert(src)
        assert "os.environ.get('SELENIUM_HEADLESS', False)" in out
        assert "page.goto" not in out

    def test_arbitrary_object_get_untouched(self):
        src = "bugs = tracker.get('bugs')"
        out = convert(src)
        assert "tracker.get('bugs')" in out
        assert "page.goto" not in out


class TestUnrelatedCloseNotRewritten:
    def test_file_close_untouched(self):
        src = "f.close()"
        out = convert(src)
        assert "f.close()" in out

    def test_arbitrary_object_close_untouched(self):
        src = "connection.close()"
        out = convert(src)
        assert "connection.close()" in out


class TestUnrelatedAttributesNotRewritten:
    def test_config_title_untouched(self):
        src = "name = config.title"
        out = convert(src)
        assert "config.title" in out
        assert "page.title()" not in out

    def test_arbitrary_current_url_untouched(self):
        src = "u = record.current_url"
        out = convert(src)
        assert "record.current_url" in out
        assert "page.url" not in out


class TestUnrelatedExecuteScriptAndScreenshotNotRewritten:
    def test_unrelated_execute_script_untouched(self):
        src = "result = some_runner.execute_script(x)"
        out = convert(src)
        assert "some_runner.execute_script(x)" in out
        assert "page.evaluate" not in out

    def test_unrelated_save_screenshot_untouched(self):
        src = "widget.save_screenshot('s.png')"
        out = convert(src)
        assert "widget.save_screenshot('s.png')" in out
        assert "page.screenshot" not in out


class TestLegitimateDriverCallsStillConvert:
    def test_driver_get_still_converts(self):
        src = 'driver.get("https://example.com")'
        out = convert(src)
        assert 'page.goto("https://example.com")' in out

    def test_self_driver_get_still_converts(self):
        src = 'self.driver.get("https://example.com")'
        out = convert(src)
        assert 'self.page.goto("https://example.com")' in out

    def test_driver_title_still_converts(self):
        src = "t = driver.title"
        out = convert(src)
        assert "t = page.title()" in out

    def test_driver_current_url_still_converts(self):
        src = "u = driver.current_url"
        out = convert(src)
        assert "u = page.url" in out

    def test_self_driver_current_url_still_converts(self):
        src = "u = self.driver.current_url"
        out = convert(src)
        assert "u = self.page.url" in out

    def test_driver_execute_script_still_converts(self):
        src = "driver.execute_script('return 1')"
        out = convert(src)
        assert "page.evaluate" in out

    def test_driver_save_screenshot_still_converts(self):
        src = "driver.save_screenshot('s.png')"
        out = convert(src)
        assert "page.screenshot" in out

    def test_driver_back_still_converts(self):
        src = "driver.back()"
        out = convert(src)
        assert "page.go_back()" in out
