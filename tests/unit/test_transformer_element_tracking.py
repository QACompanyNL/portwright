"""Element properties convert silently only on names known to hold elements.

`.text`, `.size` and `.location` exist on other objects too (a `requests`
response has `.text`). They are still converted everywhere, since an element
returned by a helper is common, but anything not known to be an element gets a
TODO and an `element_property_receiver` pattern: never a silent guess.
"""

import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer

pytestmark = pytest.mark.unit

HEADER = """from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

"""


def _convert(body: str) -> tuple[str, list[str]]:
    t = SeleniumToPlaywrightTransformer()
    out = t.convert_code(HEADER + body)
    flagged = [
        p.code_snippet
        for p in t.get_unconverted_patterns()
        if p.pattern_type == "element_property_receiver"
    ]
    return out, flagged


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('el = driver.find_element(By.ID, "w")\nprint(el.text)\n', "el.inner_text()"),
        (
            'els = driver.find_elements(By.CSS_SELECTOR, "tr")\nprint(els[0].text)\n',
            "els[0].inner_text()",
        ),
        (
            'els = driver.find_elements(By.CSS_SELECTOR, "tr")\nfirst = els[0]\nprint(first.text)\n',
            "first.inner_text()",
        ),
        (
            'for row in driver.find_elements(By.CSS_SELECTOR, "tr"):\n    print(row.size)\n',
            "row.bounding_box()",
        ),
        (
            'els = driver.find_elements(By.CSS_SELECTOR, "tr")\nnames = [e.text for e in els]\n',
            "[e.inner_text() for e in els]",
        ),
        (
            'print(driver.find_element(By.ID, "w").text)\n',
            "page.locator('#w').inner_text()",
        ),
        (
            "w = WebDriverWait(driver, 5).until(EC.visibility_of_element_located((By.ID, 'x')))\n"
            "print(w.location)\n",
            "w.bounding_box()",
        ),
        (
            'form = driver.find_element(By.ID, "f")\nfield = form.find_element(By.NAME, "q")\n'
            "print(field.text)\n",
            "field.inner_text()",
        ),
    ],
    ids=[
        "variable",
        "index",
        "indexed-variable",
        "loop",
        "comprehension",
        "direct",
        "wait",
        "nested",
    ],
)
def test_known_elements_convert_without_a_todo(body: str, expected: str) -> None:
    out, flagged = _convert(body)
    assert expected in out
    assert flagged == []
    assert "TODO" not in out


def test_self_attributes_are_tracked_whatever_the_method_order() -> None:
    body = """class T:
    def test_it(self):
        assert self.banner.text == "Hi"

    def setup_method(self):
        self.driver = webdriver.Chrome()
        self.banner = self.driver.find_element(By.ID, "banner")
"""
    out, flagged = _convert(body)
    assert 'assert self.banner.inner_text() == "Hi"' in out
    assert flagged == []


@pytest.mark.parametrize(
    ("body", "snippet"),
    [
        ('import requests\nresp = requests.get("u")\nprint(resp.text)\n', "resp.text"),
        ('el = helper.get_element("id", "x")\nprint(el.location)\n', "el.location"),
        ("def check(el):\n    return el.text\n", "el.text"),
    ],
    ids=["requests-response", "helper-return", "parameter"],
)
def test_unknown_receivers_are_converted_and_flagged(body: str, snippet: str) -> None:
    out, flagged = _convert(body)
    assert flagged == [snippet]
    assert f"# TODO: [portwright] {snippet} — Converted to" in out
    assert "restore ." in out


def test_a_name_also_assigned_something_else_is_not_known() -> None:
    body = """el = driver.find_element(By.ID, "w")
el = cache.get("w")
print(el.text)
"""
    out, flagged = _convert(body)
    assert flagged == ["el.text"]
    assert "el.inner_text()" in out


def test_one_pattern_per_flagged_access_on_stdout_shape() -> None:
    body = 'import requests\nr = requests.get("u")\nprint(r.text, r.text)\n'
    t = SeleniumToPlaywrightTransformer()
    t.convert_code(HEADER + body)
    patterns = [
        p
        for p in t.get_unconverted_patterns()
        if p.pattern_type == "element_property_receiver"
    ]
    assert len(patterns) == 2
    assert all(p.suggested_fix and p.suggested_fix != p.code_snippet for p in patterns)


def test_a_receiver_written_over_several_lines_is_quoted_on_one_line() -> None:
    """The TODO is one comment line and the snippet one stdout line: a receiver
    spanning lines once made the whole file fail to convert."""
    body = 'print(helper(\n    "a",\n    "b",\n).text)\n'
    out, flagged = _convert(body)
    assert flagged == ['helper( "a", "b", ).text']
    assert '# TODO: [portwright] helper( "a", "b", ).text — Converted to' in out
    assert ").inner_text())" in out


def test_a_long_receiver_is_shortened_in_the_todo() -> None:
    body = "print(" + "a" * 100 + "().text)\n"
    _, flagged = _convert(body)
    assert len(flagged) == 1
    assert flagged[0].endswith("….text")
    assert "\n" not in flagged[0]
