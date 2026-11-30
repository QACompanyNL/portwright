"""
Unit tests for Robot Framework keyword mapping conversions.
"""

import pytest

from portwright.rf_engine.keyword_mappings import normalize_timeout
from portwright.rf_engine.transformer import RobotFrameworkTransformer


class TestNormalizeTimeout:
    """SeleniumLibrary treats a bare number as seconds; Browser library wants
    an explicit unit, so a bare number must gain one and everything else must
    be left exactly as written."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("10", "10s"),
            ("5", "5s"),
            ("0", "0s"),
            ("2.5", "2.5s"),
            # Already carries a unit — untouched.
            ("10s", "10s"),
            ("1 min", "1 min"),
            ("500ms", "500ms"),
            ("1 minute 30 seconds", "1 minute 30 seconds"),
            # Not statically evaluable — untouched.
            ("${TIMEOUT}", "${TIMEOUT}"),
            ("${T}s", "${T}s"),
        ],
    )
    def test_normalize_timeout(self, value, expected):
        assert normalize_timeout(value) == expected


class TestWaitArgumentGeneration:
    """Regression tests for the wait-keyword argument builder.

    SeleniumLibrary's signature is (locator, timeout=None, error=None) with
    both optional args passable positionally; Browser library's is
    (selector, state, timeout=None, message=None).
    """

    def _convert(self, body: str) -> str:
        code = f"""*** Test Cases ***
Test
    {body}
"""
        return RobotFrameworkTransformer().convert_code(code)

    def test_error_kwarg_renamed_to_message(self):
        """Selenium's error= is Browser library's message=; forwarding it
        verbatim would be an unknown-argument error at runtime."""
        result = self._convert(
            "Wait Until Element Is Visible    id:msg    error=Never showed up"
        )

        assert (
            "Wait For Elements State    id=msg    visible    message=Never showed up"
            in result
        )
        assert "error=" not in result

    def test_three_positional_args_split_into_timeout_and_message(self):
        """The regression this guards: an unprefixed timeout and an unprefixed
        error message are indistinguishable by shape, so they must be told
        apart by position. Previously both became timeout=, producing a
        duplicate kwarg with the message relabelled as a timeout value."""
        result = self._convert(
            "Wait Until Element Is Visible    id:msg    10s    Element never appeared"
        )

        assert (
            "Wait For Elements State    id=msg    visible    "
            "timeout=10s    message=Element never appeared" in result
        )
        assert result.count("timeout=") == 1

    def test_bare_positional_timeout_gains_unit(self):
        """A bare number is seconds in SeleniumLibrary — make that explicit."""
        result = self._convert("Wait Until Element Is Visible    id:msg    10")

        assert "Wait For Elements State    id=msg    visible    timeout=10s" in result

    def test_bare_timeout_kwarg_gains_unit(self):
        result = self._convert("Wait Until Element Is Visible    id:msg    timeout=30")

        assert "Wait For Elements State    id=msg    visible    timeout=30s" in result

    def test_second_positional_is_the_timeout(self):
        """SeleniumLibrary's waits have no state argument: a state name in the
        timeout's place is a timeout, and Browser library rejects it as RF does."""
        result = self._convert("Wait Until Element Is Visible    id:msg    attached")

        assert (
            "Wait For Elements State    id=msg    visible    timeout=attached" in result
        )

    def test_non_default_state_keyword_keeps_its_state(self):
        """The shared helper must not collapse every wait to 'visible'."""
        result = self._convert(
            "Wait Until Element Is Not Visible    css:.modal    5    Still there"
        )

        assert (
            "Wait For Elements State    css=.modal    hidden    "
            "timeout=5s    message=Still there" in result
        )

    def test_locator_only_emits_no_trailing_empty_argument(self):
        """These mappings used to emit a stray empty third argument when given
        only a locator."""
        result = self._convert("Wait Until Page Does Not Contain Element    id:gone")

        assert "Wait For Elements State    id=gone    detached" in result
        assert "detached    \n" not in result
        assert not any(line.rstrip() != line for line in result.splitlines())

    def test_text_wait_searches_the_page_text(self):
        """SeleniumLibrary's text search: hidden text counts, substring,
        case-sensitive; the page root matches exactly when any element does."""
        result = self._convert("Wait Until Page Contains    Hello World    10")

        assert (
            "Wait For Elements State    xpath=/html[contains(., 'Hello World')]"
            "    attached    timeout=10s" in result
        )


class TestKeywordMappings:
    """Test specific keyword mapping conversions."""

    def test_execute_javascript_conversion(self):
        """Test Execute JavaScript → Evaluate JavaScript with ${None} parameter."""
        code = """*** Test Cases ***
Test
    Execute JavaScript    window.scrollTo(0, document.body.scrollHeight)
    Execute JavaScript    return document.title
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should convert to Evaluate JavaScript with ${None} as first parameter
        assert (
            "Evaluate JavaScript    ${None}    window.scrollTo(0, document.body.scrollHeight)"
            in result
        )
        # return statements should be converted to arrow functions
        assert "Evaluate JavaScript    ${None}    () => document.title" in result
        assert (
            "Execute JavaScript" not in result.split("# TODO")[0]
        )  # Not in non-comment part

    def test_input_password_keeps_the_secret_out_of_the_log(self):
        """A password variable becomes Fill Secret's $name, which Browser library
        does not log; a literal is in the test file already: Fill Text."""
        code = """*** Test Cases ***
Test
    Input Password    name:password    secret123
    Input Password    id:pass    ${PASSWORD}
    Input Password    id:pass    %{APP PASSWORD}
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert 'Fill Text    [name="password"]    secret123' in result
        assert "Fill Secret    id=pass    $PASSWORD" in result
        assert "Fill Secret    id=pass    %APP_PASSWORD" in result
        assert transformer.get_conversion_stats()["unsupported_keywords"] == 0

    def test_select_from_list_by_label_conversion(self):
        """Test Select From List By Label → Select Options By conversion."""
        code = """*** Test Cases ***
Test
    Select From List By Label    name:size    Large
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should convert to Select Options By with correct parameters
        assert 'Select Options By    [name="size"]    label    Large' in result

    def test_select_from_list_by_value_conversion(self):
        """Test Select From List By Value → Select Options By conversion."""
        code = """*** Test Cases ***
Test
    Select From List By Value    id:country    USA
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should convert to Select Options By with correct parameters
        assert "Select Options By    id=country    value    USA" in result

    def test_mouse_down_conversion(self):
        """Test Mouse Down is now unsupported (requires multi-keyword expansion)."""
        code = """*** Test Cases ***
Test
    Mouse Down    css:.element
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should be commented out as unsupported
        assert "# TODO: Manual conversion required" in result
        assert "Mouse Down" in result
        assert "Hover locator" in result and "Mouse Button down" in result

    def test_mouse_up_conversion(self):
        """Test Mouse Up is now unsupported (requires multi-keyword expansion)."""
        code = """*** Test Cases ***
Test
    Mouse Up    id:button
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should be commented out as unsupported
        assert "# TODO: Manual conversion required" in result
        assert "Mouse Up" in result
        assert "Mouse Button up" in result

    def test_wait_until_element_visible_conversion(self):
        """Test Wait Until Element Is Visible includes 'visible' state."""
        code = """*** Test Cases ***
Test
    Wait Until Element Is Visible    id:message
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should include visible state
        assert "Wait For Elements State    id=message    visible" in result

    def test_wait_until_element_visible_with_timeout(self):
        """Test Wait Until Element Is Visible with timeout parameter."""
        code = """*** Test Cases ***
Test
    Wait Until Element Is Visible    id:message    timeout=10s
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should include visible state and preserve timeout
        assert (
            "Wait For Elements State    id=message    visible    timeout=10s" in result
        )

    def test_wait_until_element_not_visible_conversion(self):
        """Test Wait Until Element Is Not Visible includes 'hidden' state."""
        code = """*** Test Cases ***
Test
    Wait Until Element Is Not Visible    css:.modal
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Should include hidden state
        assert "Wait For Elements State    css=.modal    hidden" in result

    def test_click_element_conversion(self):
        """Test Click Element → Click conversion."""
        code = """*** Test Cases ***
Test
    Click Element    id:submit
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Click    id=submit" in result

    def test_input_text_conversion(self):
        """Test Input Text → Fill Text conversion."""
        code = """*** Test Cases ***
Test
    Input Text    name:username    testuser
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert 'Fill Text    [name="username"]    testuser' in result

    def test_fill_text_value_stays_positional(self):
        """Regression guard for a post-conversion editing mistake reported from
        a real migration: ``Fill Text    id=bsn    text=${MP}``.

        Browser library's parameter is named ``txt``, so ``text=`` never binds —
        RF passes it through positionally and the field is filled with the
        literal string ``text=<value>``. The engine must never emit that shape;
        if it ever starts to, this fails rather than silently corrupting input.
        """
        code = """*** Variables ***
${MP}    990121100000000100

*** Test Cases ***
Test
    Input Text    id:bsn    ${MP}
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Fill Text    id=bsn    ${MP}" in result
        assert "text=" not in result
        assert "txt=" not in result

    def test_get_text_conversion(self):
        """Test Get Text → Get Text conversion with locator."""
        code = """*** Test Cases ***
Test
    ${text}=    Get Text    css:h1
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "${text}=    Get Text    css=h1" in result

    def test_title_should_be_conversion(self):
        """Test Title Should Be → Get Title with == operator."""
        code = """*** Test Cases ***
Test
    Title Should Be    Dashboard
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Get Title    ==    Dashboard" in result

    def test_element_text_should_be_conversion(self):
        """Test Element Text Should Be → Get Text with == operator."""
        code = """*** Test Cases ***
Test
    Element Text Should Be    css:h1    Welcome
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Get Text    css=h1 >> visible=true    ==    Welcome" in result

    def test_page_should_contain_conversion(self):
        """Test Page Should Contain → Get Text with *contains operator."""
        code = """*** Test Cases ***
Test
    Page Should Contain    Success
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert (
            "Get Element Count    xpath=/html[contains(., 'Success')]    ==    1"
            in result
        )

    def test_element_should_be_visible_conversion(self):
        """Test Element Should Be Visible → Get Element States."""
        code = """*** Test Cases ***
Test
    Element Should Be Visible    id:message
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Get Element States    id=message    *=    visible" in result

    def test_element_should_be_enabled_conversion(self):
        """Test Element Should Be Enabled → Get Element States."""
        code = """*** Test Cases ***
Test
    Element Should Be Enabled    id:submit
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert (
            "Get Element States    id=submit    validate    value & enabled and not value & readonly"
            in result
        )

    def test_capture_page_screenshot_conversion(self):
        """Test Capture Page Screenshot → Take Screenshot."""
        code = """*** Test Cases ***
Test
    Capture Page Screenshot
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Take Screenshot" in result

    def test_capture_page_screenshot_with_filename(self):
        """Test Capture Page Screenshot with filename → Take Screenshot."""
        code = """*** Test Cases ***
Test
    Capture Page Screenshot    error.png
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Note: Current implementation passes filename as-is without named parameter
        assert "Take Screenshot    error.png" in result

    def test_select_checkbox_conversion(self):
        """Test Select Checkbox → Check Checkbox."""
        code = """*** Test Cases ***
Test
    Select Checkbox    id:terms
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Check Checkbox    id=terms" in result

    def test_unselect_checkbox_conversion(self):
        """Test Unselect Checkbox → Uncheck Checkbox."""
        code = """*** Test Cases ***
Test
    Unselect Checkbox    id:newsletter
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Uncheck Checkbox    id=newsletter" in result

    def test_double_click_element_conversion(self):
        """Test Double Click Element → Click With Options with clickCount parameter."""
        code = """*** Test Cases ***
Test
    Double Click Element    css:.item
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "Click With Options    css=.item    clickCount=2" in result

    def test_get_location_conversion(self):
        """Test Get Location → Get Url."""
        code = """*** Test Cases ***
Test
    ${url}=    Get Location
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        assert "${url}=    Get Url" in result

    def test_keyword_conversion_statistics(self):
        """Test that conversion statistics accurately count conversions."""
        code = """*** Test Cases ***
Test
    Click Element        id:button
    Execute JavaScript   window.scrollTo(0, 100)
    Mouse Down           id:pass
    Get WebElements      id:upload
"""
        transformer = RobotFrameworkTransformer()
        transformer.convert_code(code)

        stats = transformer.get_conversion_stats()
        assert stats["keywords_converted"] == 2  # Click Element, Execute JavaScript
        assert stats["unsupported_keywords"] == 2  # Mouse Down, Get WebElements

    def test_get_element_attribute_dom_properties(self):
        """Test Get Element Attribute converts to Get Property for DOM properties."""
        code = """*** Test Cases ***
Test
    ${tag}=         Get Element Attribute    css:h1           tagName
    ${html}=        Get Element Attribute    id:content       innerHTML
    ${text}=        Get Element Attribute    xpath://div      textContent
    ${val}=         Get Element Attribute    name:input       value
    ${checked}=     Get Element Attribute    id:checkbox      checked
    ${disabled}=    Get Element Attribute    css:.button      disabled
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # All DOM properties should use Get Property (spaces normalized by Robot Framework)
        assert "Get Property    css=h1    tagName" in result
        assert "Get Property    id=content    innerHTML" in result
        assert "Get Property    xpath=//div    textContent" in result
        assert 'Get Property    [name="input"]    value' in result
        assert "Get Property    id=checkbox    checked" in result
        assert "Get Property    css=.button    disabled" in result

    def test_get_element_attribute_html_attributes(self):
        """Test Get Element Attribute converts to Get Attribute for HTML attributes."""
        code = """*** Test Cases ***
Test
    ${id}=          Get Element Attribute    css:div          id
    ${class}=       Get Element Attribute    id:content       class
    ${href}=        Get Element Attribute    css:a            href
    ${data}=        Get Element Attribute    id:test          data-testid
    ${aria}=        Get Element Attribute    css:.menu        aria-label
    ${role}=        Get Element Attribute    id:main          role
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # All HTML attributes should use Get Attribute (spaces normalized by Robot Framework)
        assert "Get Attribute    css=div    id" in result
        assert "Get Attribute    id=content    class" in result
        assert "Get Attribute    css=a    href" in result
        assert "Get Attribute    id=test    data-testid" in result
        assert "Get Attribute    css=.menu    aria-label" in result
        assert "Get Attribute    id=main    role" in result

    def test_get_element_attribute_mixed_cases(self):
        """Test Get Element Attribute with both properties and attributes in same test."""
        code = """*** Test Cases ***
Test
    ${tag}=     Get Element Attribute    css:h1       tagName
    ${id}=      Get Element Attribute    css:h1       id
    ${value}=   Get Element Attribute    name:field   value
    ${type}=    Get Element Attribute    name:field   type
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # tagName and value are properties (spaces normalized by Robot Framework)
        assert "Get Property    css=h1    tagName" in result
        assert 'Get Property    [name="field"]    value' in result
        # id and type are attributes
        assert "Get Attribute    css=h1    id" in result
        assert 'Get Attribute    [name="field"]    type' in result

    def test_press_keys_converts_selenium_key_names(self):
        """Test Press Keys converts Selenium key names to Playwright key names."""
        code = """*** Test Cases ***
Test
    Press Keys    name:input    ARROW_LEFT    ARROW_RIGHT
    Press Keys    id:field      ENTER    TAB
    Press Keys    css:.input    BACKSPACE    DELETE
    Press Keys    xpath://div   HOME    END
    Press Keys    id:test       CONTROL    A
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # All Selenium key names should be converted to Playwright names (spacing normalized)
        # SeleniumLibrary clicks the element, then sends the keys to the focus
        assert (
            '    Click    [name="input"]\n'
            "    Keyboard Key    press    ArrowLeft\n"
            "    Keyboard Key    press    ArrowRight\n" in result
        )
        assert (
            "Keyboard Key    press    Enter\n    Keyboard Key    press    Tab" in result
        )
        assert (
            "Keyboard Key    press    Backspace\n    Keyboard Key    press    Delete"
            in result
        )
        assert "    Click    xpath=//div\n    Keyboard Key    press    Home" in result
        assert (
            "Keyboard Key    press    Control\n    Keyboard Key    press    A" in result
        )

    def test_get_element_count_locator_conversion(self):
        """Test Get Element Count converts locators (pass-through keyword)."""
        code = """*** Test Cases ***
Test
    ${count}=    Get Element Count    css:a
    ${count2}=   Get Element Count    xpath://div
    ${count3}=   Get Element Count    id:content
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        # Get Element Count is same keyword but locators should be converted (spacing normalized)
        assert "${count}=    Get Element Count    css=a" in result
        assert "${count2}=    Get Element Count    xpath=//div" in result
        assert "${count3}=    Get Element Count    id=content" in result
