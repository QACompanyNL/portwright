import libcst as cst

from portwright.ast_engine import locator_mappings
from portwright.ast_engine.visitors.attribute_visitor import AttributeVisitor
from portwright.ast_engine.visitors.call_visitor import CallVisitor
from portwright.ast_engine.visitors.import_visitor import ImportVisitor


def test_convert_by_locator_to_playwright_selector():
    assert (
        locator_mappings.convert_by_locator_to_playwright_selector("By.ID", "u") == "#u"
    )
    assert (
        locator_mappings.convert_by_locator_to_playwright_selector("By.NAME", "x")
        == '[name="x"]'
    )
    assert (
        locator_mappings.convert_by_locator_to_playwright_selector("By.XPATH", "//div")
        == "//div"
    )


def test_get_playwright_method_for_selenium_method():
    assert (
        locator_mappings.get_playwright_method_for_selenium_method(
            "send_keys", "element"
        )
        == "fill"
    )
    assert (
        locator_mappings.get_playwright_method_for_selenium_method("get", "driver")
        == "goto"
    )
    assert locator_mappings.should_remove_method("quit") is True


def test_import_visitor_transforms_and_removes():
    stats = {
        "imports_converted": 0,
        "locators_converted": 0,
        "actions_converted": 0,
        "cleanups_applied": 0,
    }
    v = ImportVisitor(stats)

    # Transform selenium.webdriver -> playwright.sync_api and webdriver -> sync_playwright
    stmt = cst.parse_statement("from selenium.webdriver import webdriver")
    import_node = stmt.body[0]
    res = v.leave_ImportFrom(import_node, import_node)
    assert res is not cst.RemovalSentinel.REMOVE
    # module should be converted to playwright.sync_api
    # module should be converted to playwright.sync_api (string check is robust)
    assert "playwright" in str(res.module)

    # selenium.webdriver.common.by import By should be removed (mapped to None)
    stmt2 = cst.parse_statement("from selenium.webdriver.common.by import By")
    node2 = stmt2.body[0]
    res2 = v.leave_ImportFrom(node2, node2)
    assert res2 == cst.RemovalSentinel.REMOVE


def test_import_visitor_leaves_unmapped_selenium_submodule_untouched():
    """`selenium.webdriver.common` isn't a key in IMPORT_MAPPINGS (only the
    deeper `.by` submodule is). It must NOT be silently deleted just
    because `IMPORT_MAPPINGS.get()` returns None for unknown keys too —
    that used to leave aliased usages like `by.By.CSS_SELECTOR` dangling
    with no import at all. It should be left in place for the residue
    detector to flag instead.
    """
    stats = {
        "imports_converted": 0,
        "locators_converted": 0,
        "actions_converted": 0,
        "cleanups_applied": 0,
    }
    v = ImportVisitor(stats)

    stmt = cst.parse_statement("from selenium.webdriver.common import by")
    node = stmt.body[0]
    res = v.leave_ImportFrom(node, node)

    assert res is not cst.RemovalSentinel.REMOVE
    assert stats["imports_converted"] == 0


def test_attribute_visitor_transforms_driver_props():
    stats = {
        "imports_converted": 0,
        "locators_converted": 0,
        "actions_converted": 0,
        "cleanups_applied": 0,
    }
    v = AttributeVisitor(stats)

    # self.driver.current_url -> self.page.url
    node = cst.Attribute(
        value=cst.Attribute(value=cst.Name("self"), attr=cst.Name("driver")),
        attr=cst.Name("current_url"),
    )
    out = v.leave_Attribute(node, node)
    assert isinstance(out, cst.Attribute)
    assert out.attr.value == "url"
    # self.driver.title -> self.page.title
    node2 = cst.Attribute(
        value=cst.Attribute(value=cst.Name("self"), attr=cst.Name("driver")),
        attr=cst.Name("title"),
    )
    out2 = v.leave_Attribute(node2, node2)
    assert out2.attr.value == "title"


def test_call_visitor_find_element_and_get_attribute():
    stats = {
        "imports_converted": 0,
        "locators_converted": 0,
        "actions_converted": 0,
        "cleanups_applied": 0,
    }
    v = CallVisitor(stats)

    # self.driver.find_element(By.ID, 'x') -> self.page.locator('#x')
    call = cst.parse_expression("self.driver.find_element(By.ID, 'x')")
    out = v.leave_Call(call, call)
    assert (
        "locator" in out.func.attr.value
        if isinstance(out.func, cst.Attribute)
        else True
    )

    # el.get_attribute('value') -> el.input_value()
    call2 = cst.parse_expression('el.get_attribute("value")')
    out2 = v.leave_Call(call2, call2)
    # resulting function name should be input_value
    if isinstance(out2.func, cst.Attribute):
        assert out2.func.attr.value == "input_value"
