"""Selenium browser options are removed with the browser setup, never silently.

Playwright has no options object: the object and every statement configuring it
go, whatever the variable is called, and the browser setup gets one TODO and a
`browser_options` pattern listing what was dropped. Before, a short variable name
or `webdriver.ChromeOptions()` left statements behind that raised NameError,
with `unconverted: 0`.
"""

import pytest

from portwright.ast_engine.transformer import SeleniumToPlaywrightTransformer

pytestmark = pytest.mark.unit


def _convert(src: str) -> tuple[str, list[str]]:
    t = SeleniumToPlaywrightTransformer()
    out = t.convert_code(src)
    snippets = [
        p.code_snippet
        for p in t.get_unconverted_patterns()
        if p.pattern_type == "browser_options"
    ]
    return out, snippets


def _assert_no_option_object_left(out: str, name: str) -> None:
    compile(out, "<converted>", "exec")
    assert all(
        not line.strip().startswith(f"{name}.")
        and not line.strip().startswith(f"{name} =")
        for line in out.splitlines()
    )


@pytest.mark.parametrize(
    ("src", "name", "snippet"),
    [
        (
            "from selenium import webdriver\n"
            "from selenium.webdriver.chrome.options import Options\n"
            "o = Options()\n"
            'o.add_argument("--headless=new")\n'
            "driver = webdriver.Chrome(options=o)\n",
            "o",
            'o.add_argument("--headless=new")',
        ),
        (
            "from selenium import webdriver\n"
            "opts = webdriver.ChromeOptions()\n"
            'opts.add_argument("--window-size=1280,800")\n'
            "driver = webdriver.Chrome(options=opts)\n",
            "opts",
            'opts.add_argument("--window-size=1280,800")',
        ),
        (
            "from selenium import webdriver\n"
            "from selenium.webdriver.chrome.options import Options\n"
            "chrome_options = Options()\n"
            'chrome_options.add_argument("--proxy-server=http://p:8080")\n'
            "chrome_options.headless = True\n"
            "driver = webdriver.Chrome(options=chrome_options)\n",
            "chrome_options",
            'chrome_options.add_argument("--proxy-server=http://p:8080"); '
            "chrome_options.headless = True",
        ),
    ],
    ids=["Options", "webdriver.ChromeOptions", "attribute-setting"],
)
def test_options_are_removed_and_listed_on_the_browser_setup(
    src: str, name: str, snippet: str
) -> None:
    out, snippets = _convert(src)
    assert snippets == [snippet]
    _assert_no_option_object_left(out, name)
    lines = out.splitlines()
    todo = next(
        i for i, line in enumerate(lines) if "Browser options not carried over" in line
    )
    assert lines[todo + 1] == "playwright = sync_playwright().start()"


def test_options_in_a_setup_method() -> None:
    src = (
        "from selenium import webdriver\n"
        "from selenium.webdriver.chrome.options import Options\n"
        "class T:\n"
        "    def setup_method(self):\n"
        "        o = Options()\n"
        '        o.add_experimental_option("prefs", {"a": 1})\n'
        "        self.driver = webdriver.Chrome(options=o)\n"
    )
    out, snippets = _convert(src)
    assert snippets == ['o.add_experimental_option("prefs", {"a": 1})']
    assert "        # TODO: [portwright] Browser options not carried over:" in out
    assert "o.add_experimental_option" not in out.split("# TODO")[0]
    _assert_no_option_object_left(out, "o")


def test_options_the_converter_cannot_see_into_are_flagged() -> None:
    src = (
        "from selenium import webdriver\n"
        "with webdriver.Chrome(options=make_opts()) as driver:\n"
        '    driver.get("https://e.com")\n'
    )
    out, snippets = _convert(src)
    assert snippets == ["options=make_opts()"]
    assert out.splitlines()[1].startswith(
        "# TODO: [portwright] Browser options not carried over: options=make_opts()"
    )


def test_a_helper_returning_options_is_flagged_where_it_returns() -> None:
    src = (
        "from selenium.webdriver.chrome.options import Options\n"
        "def build():\n"
        "    o = Options()\n"
        '    o.add_argument("--lang=nl")\n'
        "    return o\n"
    )
    out, snippets = _convert(src)
    assert snippets == ['o.add_argument("--lang=nl")']
    assert (
        '    # TODO: [portwright] Browser options not carried over: o.add_argument("--lang=nl")'
        in out
    )
    assert "    return o\n" in out


def test_each_browser_setup_lists_only_its_own_settings() -> None:
    src = (
        "from selenium import webdriver\n"
        "a = webdriver.ChromeOptions()\n"
        'a.add_argument("--one")\n'
        "driver = webdriver.Chrome(options=a)\n"
        "b = webdriver.FirefoxOptions()\n"
        'b.add_argument("--two")\n'
        "driver = webdriver.Firefox(options=b)\n"
    )
    _, snippets = _convert(src)
    assert snippets == ['a.add_argument("--one")', 'b.add_argument("--two")']


def test_no_options_no_todo() -> None:
    out, snippets = _convert(
        "from selenium import webdriver\ndriver = webdriver.Chrome()\n"
    )
    assert snippets == []
    assert "TODO" not in out


def test_settings_are_not_carried_into_the_next_file() -> None:
    t = SeleniumToPlaywrightTransformer()
    t.convert_code(
        "from selenium.webdriver.chrome.options import Options\n"
        "o = Options()\n"
        'o.add_argument("--x")\n'
    )
    t.convert_code("from selenium import webdriver\ndriver = webdriver.Chrome()\n")
    assert [
        p for p in t.get_unconverted_patterns() if p.pattern_type == "browser_options"
    ] == []
