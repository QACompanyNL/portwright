"""
Unit tests for Robot Framework IF/ELSE/FOR block indentation preservation.
"""

from portwright.rf_engine.transformer import RobotFrameworkTransformer


class TestIfElseIndentation:
    """Test that IF/ELSE IF/ELSE blocks preserve correct indentation."""

    def test_simple_if_preserves_indentation(self):
        """Keywords inside a simple IF block keep their 8-space indent."""
        code = """*** Test Cases ***
Test
    IF    ${x} == 1
        Click Element    id:btn
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        if_line = [line for line in lines if line.strip().startswith("IF")][0]
        click_line = [line for line in lines if line.strip().startswith("Click")][0]
        end_line = [line for line in lines if line.strip() == "END"][0]

        assert if_line.startswith("    IF")
        assert click_line.startswith("        Click")
        assert end_line.startswith("    END")

    def test_if_else_if_else_preserves_indentation(self):
        """All branches of IF/ELSE IF/ELSE keep correct indentation."""
        code = """*** Test Cases ***
Test
    IF    ${x} == 1
        Click Element    id:a
    ELSE IF    ${x} == 2
        Input Text    id:b    hello
    ELSE
        Log    other
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        assert any(line == "    IF    ${x} == 1" for line in lines)
        assert any(line == "        Click    id=a" for line in lines)
        assert any(line == "    ELSE IF    ${x} == 2" for line in lines)
        assert any(line == "        Fill Text    id=b    hello" for line in lines)
        assert any(line == "    ELSE" for line in lines)
        assert any(line == "        Log    other" for line in lines)
        assert any(line == "    END" for line in lines)

    def test_inline_if_expansion_preserves_indentation(self):
        """An inline IF expanded to multi-line keeps correct indentation."""
        code = """*** Test Cases ***
Test
    IF    ${x} == 1    Click Element    id:btn
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        if_line = [line for line in lines if line.strip().startswith("IF")][0]
        click_line = [line for line in lines if line.strip().startswith("Click")][0]
        end_line = [line for line in lines if line.strip() == "END"][0]

        assert if_line.startswith("    IF")
        assert click_line.startswith("        Click")
        assert end_line.startswith("    END")

    def test_if_with_unsupported_keyword_preserves_indentation(self):
        """TODO comments for unsupported keywords inside IF keep 8-space indent."""
        code = """*** Test Cases ***
Test
    IF    ${x} == 1
        Mouse Down    id:pass
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        todo_line = [line for line in lines if "TODO" in line][0]
        assert todo_line.startswith("        # TODO")

    def test_nested_if_inside_for_preserves_indentation(self):
        """IF nested inside a FOR loop preserves deeper indentation levels."""
        code = """*** Test Cases ***
Test
    FOR    ${i}    IN RANGE    3
        IF    ${i} == 1
            Click Element    id:btn
        END
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        for_line = [line for line in lines if line.strip().startswith("FOR")][0]
        if_line = [line for line in lines if line.strip().startswith("IF")][0]
        click_line = [line for line in lines if line.strip().startswith("Click")][0]
        inner_end = [line for line in lines if line == "        END"][0]
        outer_end = [line for line in lines if line == "    END"][0]

        assert for_line.startswith("    FOR")
        assert if_line.startswith("        IF")
        assert click_line.startswith("            Click")
        assert inner_end == "        END"
        assert outer_end == "    END"

    def test_nested_for_inside_if_preserves_indentation(self):
        """FOR nested inside an IF preserves deeper indentation levels."""
        code = """*** Test Cases ***
Test
    IF    ${x}
        FOR    ${i}    IN RANGE    3
            Click Element    id:btn
        END
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        if_line = [line for line in lines if line.strip().startswith("IF")][0]
        for_line = [line for line in lines if line.strip().startswith("FOR")][0]
        click_line = [line for line in lines if line.strip().startswith("Click")][0]

        assert if_line.startswith("    IF")
        assert for_line.startswith("        FOR")
        assert click_line.startswith("            Click")

    def test_inline_if_inside_for_expands_correctly(self):
        """Inline IF inside a FOR gets body indent at 12 spaces."""
        code = """*** Test Cases ***
Test
    FOR    ${i}    IN RANGE    3
        IF    ${i} == 1    Click Element    id:btn
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        for_line = [line for line in lines if line.strip().startswith("FOR")][0]
        if_line = [line for line in lines if line.strip().startswith("IF")][0]
        click_line = [line for line in lines if line.strip().startswith("Click")][0]
        if_end = [line for line in lines if line == "        END"][0]
        for_end = [line for line in lines if line == "    END"][0]

        assert for_line.startswith("    FOR")
        assert if_line.startswith("        IF")
        assert click_line.startswith("            Click")
        assert if_end == "        END"
        assert for_end == "    END"

    def test_open_browser_expansion_inside_if_preserves_indent(self):
        """Open Browser → New Browser + New Page inside IF keeps 8-space indent."""
        code = """*** Test Cases ***
Test
    IF    ${x} == 1
        Open Browser    https://example.com    chrome
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        browser_line = [
            line for line in lines if line.strip().startswith("New Browser")
        ][0]
        page_line = [line for line in lines if line.strip().startswith("New Page")][0]

        assert browser_line.startswith("        New Browser")
        assert page_line.startswith("        New Page")


class TestForLoopIndentation:
    """Test that FOR loops preserve correct indentation."""

    def test_for_loop_preserves_indentation(self):
        """Keywords inside a FOR loop keep their 8-space indent."""
        code = """*** Test Cases ***
Test
    FOR    ${i}    IN RANGE    3
        Click Element    id:btn
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        for_line = [line for line in lines if line.strip().startswith("FOR")][0]
        click_line = [line for line in lines if line.strip().startswith("Click")][0]
        end_line = [line for line in lines if line.strip() == "END"][0]

        assert for_line.startswith("    FOR")
        assert click_line.startswith("        Click")
        assert end_line.startswith("    END")

    def test_for_loop_with_unsupported_keyword_preserves_indentation(self):
        """TODO comments for unsupported keywords inside FOR keep 8-space indent."""
        code = """*** Test Cases ***
Test
    FOR    ${i}    IN RANGE    3
        Mouse Down    id:pass
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        todo_line = [line for line in lines if "TODO" in line][0]
        assert todo_line.startswith("        # TODO")


class TestKeywordBodyIndentation:
    """Test that user-defined keyword bodies preserve indentation."""

    def test_keyword_if_block_preserves_indentation(self):
        """IF inside a user keyword keeps correct indentation."""
        code = """*** Keywords ***
My Keyword
    IF    ${x}
        Click Element    id:btn
    END
"""
        transformer = RobotFrameworkTransformer()
        result = transformer.convert_code(code)

        lines = result.splitlines()
        click_line = [line for line in lines if line.strip().startswith("Click")][0]
        assert click_line.startswith("        Click")
