"""Tests for new Python coverage: execute_script, screenshots, Select, Keys.*,
switch_to, cookies, selenium.common.exceptions, and context-manager browser setup."""

import ast
from pathlib import Path

import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer
from portwright.pipeline.converter import ConversionPipeline

pytestmark = pytest.mark.unit


def assert_valid_python(code: str) -> None:
    ast.parse(code)


def convert(src: str) -> str:
    t = SeleniumToPlaywrightTransformer()
    return t.convert_code(src)


def convert_with_patterns(src: str):
    t = SeleniumToPlaywrightTransformer()
    code = t.convert_code(src)
    return code, t.get_unconverted_patterns()


# ── execute_script ────────────────────────────────────────────────────────────


class TestExecuteScript:
    def test_return_script_becomes_arrow_function(self):
        src = "driver.execute_script('return document.title')"
        out = convert(src)
        assert "page.evaluate" in out
        assert "() => document.title" in out

    def test_non_return_script_becomes_block_arrow(self):
        src = "driver.execute_script(\"document.body.style.zoom='0.5'\")"
        out = convert(src)
        assert "page.evaluate" in out

    def test_adds_todo_comment(self):
        src = "driver.execute_script('return 1')"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_self_driver_becomes_self_page(self):
        src = "self.driver.execute_script('return document.title')"
        out = convert(src)
        assert "self.page.evaluate" in out

    def test_emits_unconverted_pattern(self):
        src = "driver.execute_script('return 1')"
        _, patterns = convert_with_patterns(src)
        assert len(patterns) == 1
        assert (
            "execute_script" in patterns[0].code_snippet
            or "execute_script" in patterns[0].pattern_type
            or "Verify" in patterns[0].suggested_fix
        )


# ── screenshots ───────────────────────────────────────────────────────────────


class TestScreenshots:
    def test_save_screenshot(self):
        src = "driver.save_screenshot('shot.png')"
        out = convert(src)
        assert "page.screenshot" in out
        assert "path" in out
        assert "'shot.png'" in out

    def test_get_screenshot_as_file(self):
        src = "driver.get_screenshot_as_file('/tmp/out.png')"
        out = convert(src)
        assert "page.screenshot" in out
        assert "path" in out

    def test_self_driver(self):
        src = "self.driver.save_screenshot('s.png')"
        out = convert(src)
        assert "self.page.screenshot" in out


# ── Select dropdowns ──────────────────────────────────────────────────────────


class TestSelectDropdown:
    def test_select_by_value(self):
        src = "Select(driver.find_element(By.ID, 'sel')).select_by_value('opt')"
        out = convert(src)
        assert "select_option" in out
        assert "value" in out

    def test_select_by_visible_text(self):
        src = "Select(el).select_by_visible_text('Option A')"
        out = convert(src)
        assert "select_option" in out
        assert "label" in out

    def test_select_by_index(self):
        src = "Select(el).select_by_index(2)"
        out = convert(src)
        assert "select_option" in out
        assert "index" in out

    def test_find_element_inside_select_is_also_converted(self):
        src = """from selenium.webdriver.common.by import By
Select(driver.find_element(By.ID, 'country')).select_by_value('nl')
"""
        out = convert(src)
        assert "locator('#country')" in out
        assert "select_option" in out
        assert "value" in out


# ── Keys.* → press() ─────────────────────────────────────────────────────────


class TestKeysPress:
    def test_keys_return_becomes_press_enter(self):
        src = "element.send_keys(Keys.RETURN)"
        out = convert(src)
        assert ".press(" in out
        assert "Enter" in out
        assert ".fill(" not in out

    def test_keys_tab(self):
        src = "el.send_keys(Keys.TAB)"
        out = convert(src)
        assert '.press("Tab")' in out

    def test_keys_escape(self):
        src = "el.send_keys(Keys.ESCAPE)"
        out = convert(src)
        assert "Escape" in out

    def test_keys_arrow_left(self):
        src = "el.send_keys(Keys.ARROW_LEFT)"
        out = convert(src)
        assert "ArrowLeft" in out

    def test_send_keys_with_text_still_becomes_fill(self):
        src = "el.send_keys('hello')"
        out = convert(src)
        assert ".fill(" in out
        assert ".press(" not in out


# ── switch_to.* → TODO ───────────────────────────────────────────────────────


class TestSwitchTo:
    def test_switch_to_frame_gets_todo(self):
        src = "driver.switch_to.frame('mainframe')"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "frame" in out.lower()

    def test_switch_to_frame_emits_unconverted_pattern(self):
        src = "driver.switch_to.frame('f')"
        _, patterns = convert_with_patterns(src)
        assert len(patterns) == 1

    def test_switch_to_window_gets_todo(self):
        src = "driver.switch_to.window(handle)"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "window" in out.lower()

    def test_switch_to_alert_gets_todo(self):
        src = "driver.switch_to.alert"
        # This is an attribute access, not a call — no transformation expected
        out = convert(src)
        # Should not crash
        assert out is not None

    def test_switch_to_alert_call_gets_todo(self):
        src = "driver.switch_to.alert.accept()"
        out = convert(src)
        assert out is not None  # shouldn't crash; alert call handled gracefully

    def test_original_line_preserved_after_todo(self):
        src = "driver.switch_to.frame('mainframe')"
        out = convert(src)
        # TODO comment appears before the original line
        lines = out.splitlines()
        todo_idx = next(i for i, line in enumerate(lines) if "TODO" in line)
        assert any("switch_to" in line for line in lines[todo_idx:])


class TestUnsupportedPatternSnippetFixSplit:
    """`snippet` and `fix` must carry distinct content — matching the RF
    engine's `unsupported_keyword` contract (snippet = original code, fix =
    guidance) — rather than duplicating the same string into both fields.
    """

    def test_switch_to_frame_snippet_is_code_not_guidance(self):
        src = "driver.switch_to.frame('f')"
        _, patterns = convert_with_patterns(src)
        assert patterns[0].code_snippet == "switch_to.frame()"

    def test_switch_to_frame_fix_is_guidance_not_code(self):
        src = "driver.switch_to.frame('f')"
        _, patterns = convert_with_patterns(src)
        assert "frame_locator" in patterns[0].suggested_fix
        assert patterns[0].suggested_fix != patterns[0].code_snippet

    def test_action_chains_snippet_and_fix_differ(self):
        src = "ActionChains(driver).click().perform()"
        _, patterns = convert_with_patterns(src)
        residue = [p for p in patterns if p.pattern_type == "unsupported_pattern"]
        assert len(residue) == 1
        assert residue[0].code_snippet != residue[0].suggested_fix
        assert residue[0].code_snippet == "ActionChains"


# ── cookies → TODO ────────────────────────────────────────────────────────────


class TestCookies:
    def test_add_cookie_gets_todo(self):
        src = "driver.add_cookie({'name': 'x', 'value': 'y'})"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "add_cookie" in out or "cookie" in out.lower()

    def test_get_cookies_gets_todo(self):
        src = "driver.get_cookies()"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_delete_all_cookies_gets_todo(self):
        src = "driver.delete_all_cookies()"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_delete_cookie_gets_todo(self):
        src = "driver.delete_cookie('session')"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_cookie_emits_unconverted_pattern(self):
        src = "driver.add_cookie({'name': 'x', 'value': 'y'})"
        _, patterns = convert_with_patterns(src)
        assert len(patterns) == 1

    def test_original_line_preserved_after_todo(self):
        src = "driver.add_cookie({'name': 'x', 'value': 'y'})"
        out = convert(src)
        assert "add_cookie" in out


# ── Additional screenshots ───────────────────────────────────────────────────


class TestScreenshotsExtra:
    def test_get_screenshot_as_png(self):
        src = "data = driver.get_screenshot_as_png()"
        out = convert(src)
        assert "page.screenshot" in out

    def test_get_screenshot_as_base64(self):
        src = "b64 = driver.get_screenshot_as_base64()"
        out = convert(src)
        assert "page.screenshot" in out


# ── Alert chains ──────────────────────────────────────────────────────────────


class TestAlertChain:
    def test_alert_accept_gets_todo(self):
        src = "driver.switch_to.alert.accept()"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "alert" in out.lower()

    def test_alert_dismiss_gets_todo(self):
        src = "driver.switch_to.alert.dismiss()"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_alert_send_keys_gets_todo(self):
        src = "driver.switch_to.alert.send_keys('yes')"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_self_driver_alert_gets_todo(self):
        src = "self.driver.switch_to.alert.accept()"
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_alert_original_line_preserved(self):
        src = "driver.switch_to.alert.accept()"
        out = convert(src)
        assert "accept" in out


# ── switch_to.parent_frame ────────────────────────────────────────────────────


class TestSwitchToParentFrame:
    def test_parent_frame_gets_todo(self):
        src = "driver.switch_to.parent_frame()"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "frame" in out.lower()


# ── execute_async_script ──────────────────────────────────────────────────────


class TestExecuteAsyncScript:
    def test_execute_async_script_gets_todo(self):
        src = "driver.execute_async_script('arguments[0](42)')"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "execute_async_script" in out


# ── ActionChains ──────────────────────────────────────────────────────────────


class TestActionChains:
    def test_action_chains_perform_gets_todo(self):
        src = "ActionChains(driver).move_to_element(el).click().perform()"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "ActionChains" in out or "mouse" in out.lower()

    def test_drag_and_drop_gets_todo(self):
        src = "ActionChains(driver).drag_and_drop(src_el, dst_el).perform()"
        out = convert(src)
        assert "TODO: [portwright]" in out


# ── Window handles ────────────────────────────────────────────────────────────


class TestWindowHandles:
    def test_current_window_handle_gets_todo(self):
        src = "handle = driver.current_window_handle"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "current_window_handle" in out

    def test_window_handles_gets_todo(self):
        src = "handles = driver.window_handles"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "window_handles" in out

    def test_self_driver_window_handles_gets_todo(self):
        src = "handles = self.driver.window_handles"
        out = convert(src)
        assert "TODO: [portwright]" in out


# ── selenium.common.exceptions ──────────────────────────────────────────────


class TestSeleniumExceptions:
    def test_no_such_element_exception_renamed_in_except_clause(self):
        src = """
from selenium.common.exceptions import NoSuchElementException
try:
    x = 1
except NoSuchElementException:
    pass
"""
        out = convert(src)
        assert "NoSuchElementException" not in out
        assert "TimeoutError" in out
        assert_valid_python(out)

    def test_timeout_exception_renamed(self):
        src = """
from selenium.common.exceptions import TimeoutException
try:
    x = 1
except TimeoutException:
    pass
"""
        out = convert(src)
        assert "TimeoutException" not in out
        assert "TimeoutError" in out
        assert_valid_python(out)

    def test_multiple_exceptions_mapping_to_same_name_deduped_in_import(self):
        src = """
from selenium.common.exceptions import NoSuchElementException, TimeoutException
try:
    x = 1
except NoSuchElementException:
    pass
except TimeoutException:
    pass
"""
        out = convert(src)
        assert_valid_python(out)
        import_lines = [
            line
            for line in out.splitlines()
            if "playwright.sync_api import TimeoutError" in line
        ]
        assert len(import_lines) == 1
        assert import_lines[0].count("TimeoutError") == 1

    def test_generic_exception_maps_to_error(self):
        src = """
from selenium.common.exceptions import WebDriverException
try:
    x = 1
except WebDriverException:
    pass
"""
        out = convert(src)
        assert "WebDriverException" not in out
        assert "Error" in out
        assert_valid_python(out)

    def test_tuple_of_exceptions_in_except_clause(self):
        src = """
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
try:
    x = 1
except (NoSuchElementException, StaleElementReferenceException):
    pass
"""
        out = convert(src)
        assert "NoSuchElementException" not in out
        assert "StaleElementReferenceException" not in out
        assert_valid_python(out)

    def test_import_alias_itself_not_double_renamed(self):
        # Regression: ExceptionNameVisitor must not fire on the Name node
        # inside the ImportFrom statement itself (visit_ImportFrom returns False).
        src = """
from selenium.common.exceptions import NoSuchElementException
raise NoSuchElementException()
"""
        out = convert(src)
        assert_valid_python(out)
        assert out.count("TimeoutError") == 2  # import + usage


# ── Context manager browser setup ───────────────────────────────────────────


class TestContextManagerBrowserSetup:
    def test_with_webdriver_chrome_as_driver_renamed_to_page(self):
        src = """
from selenium import webdriver

def f():
    with webdriver.Chrome() as driver:
        driver.get("https://example.com")
"""
        out = convert(src)
        assert "as page:" in out
        assert "page.goto(" in out
        assert "as driver:" not in out
        assert_valid_python(out)

    def test_unrelated_with_statement_untouched(self):
        src = """
def f():
    with open("file.txt") as fh:
        data = fh.read()
"""
        out = convert(src)
        assert "as fh:" in out
        assert_valid_python(out)


# ── Select multi-select ──────────────────────────────────────────────────────


class TestSelectMultiSelect:
    def test_deselect_all_becomes_select_option_empty_list(self):
        src = """
from selenium.webdriver.support.ui import Select
from selenium.webdriver.common.by import By

Select(driver.find_element(By.ID, "x")).deselect_all()
"""
        out = convert(src)
        assert "select_option([])" in out
        assert_valid_python(out)

    def test_deselect_by_value_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import Select
Select(el).deselect_by_value("a")
"""
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "deselect_by_value" in out

    def test_deselect_by_visible_text_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import Select
Select(el).deselect_by_visible_text("Option A")
"""
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_deselect_by_index_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import Select
Select(el).deselect_by_index(1)
"""
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_options_property_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import Select
opts = Select(el).options
"""
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "options" in out

    def test_all_selected_options_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import Select
opts = Select(el).all_selected_options
"""
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_first_selected_option_gets_todo(self):
        src = """
from selenium.webdriver.support.ui import Select
opt = Select(el).first_selected_option
"""
        out = convert(src)
        assert "TODO: [portwright]" in out

    def test_single_select_by_value_still_works(self):
        # Regression: new deselect handling shouldn't break existing select_by_* support
        src = """
from selenium.webdriver.support.ui import Select
Select(el).select_by_value("opt")
"""
        out = convert(src)
        assert "select_option(value" in out
        assert "TODO" not in out


# ── Window size / fullscreen ─────────────────────────────────────────────────


class TestWindowSizeMisc:
    def test_get_window_size_gets_todo(self):
        src = "driver.get_window_size()"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "get_window_size" in out

    def test_fullscreen_window_gets_todo(self):
        src = "driver.fullscreen_window()"
        out = convert(src)
        assert "TODO: [portwright]" in out
        assert "fullscreen_window" in out

    def test_set_window_size_still_removed_silently(self):
        # Regression: set_window_size was already handled via removal, must stay that way
        src = "driver.set_window_size(1024, 768)"
        out = convert(src)
        assert "set_window_size" not in out
        assert "TODO" not in out


# ── Pipeline integration ──────────────────────────────────────────────────────


class TestPipelineUnconvertedPatterns:
    def test_python_pipeline_returns_unconverted_patterns(self):
        pipeline = ConversionPipeline()
        src = "driver.switch_to.frame('f')\ndriver.add_cookie({'name': 'x', 'value': 'y'})"
        result = pipeline.convert(src, file_path=Path("test.py"))
        assert len(result.unconverted_patterns) == 2
