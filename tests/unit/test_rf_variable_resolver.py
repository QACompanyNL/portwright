"""
Unit tests for Robot Framework variable resolution and locator prefix inference.

The bug these guard against: a suite stores an XPath in a variable and passes it
bare (``Get Text    ${ROW}``). The argument text carries no strategy hint, so a
purely syntactic converter falls back to ``--default-prefix`` and emits
``id=${ROW}`` — a locator that silently never matches.
"""

import pytest

from portwright.rf_engine.locator_converter import convert_selenium_locator
from portwright.rf_engine.transformer import RobotFrameworkTransformer
from portwright.rf_engine.variable_resolver import (
    PREFIX_ALREADY_PRESENT,
    collect_variables,
    collect_variables_from_model,
    infer_prefix_from_value,
    normalize_variable_name,
    resolve_variable_value,
)


class TestNormalizeVariableName:
    """RF matches variable names case-insensitively, ignoring spaces/underscores."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("${MY_VAR}", "myvar"),
            ("${myvar}", "myvar"),
            ("${My Var}", "myvar"),
            ("MY_VAR", "myvar"),
            ("@{LIST_VAR}", "listvar"),
            ("&{DICT_VAR}", "dictvar"),
        ],
    )
    def test_names_normalize_to_same_key(self, raw, expected):
        assert normalize_variable_name(raw) == expected


class TestInferPrefixFromValue:
    @pytest.mark.parametrize(
        "value",
        [
            "//table[@id='results']//tr",
            "/html/body/div",
            "(//div[@class='x'])[1]",
            ".//span",
            "..",
        ],
    )
    def test_xpath_shapes(self, value):
        assert infer_prefix_from_value(value) == "xpath"

    @pytest.mark.parametrize("value", ["#main", ".btn-primary", "[data-test='x']"])
    def test_css_shapes(self, value):
        assert infer_prefix_from_value(value) == "css"

    @pytest.mark.parametrize("value", ["xpath=//div", "css=.foo", "id=submit"])
    def test_value_already_carrying_a_strategy(self, value):
        """Must not stack a second prefix onto an already-prefixed value."""
        assert infer_prefix_from_value(value) == PREFIX_ALREADY_PRESENT

    @pytest.mark.parametrize("value", ["submitButton", "user_name", ""])
    def test_undecidable_values(self, value):
        assert infer_prefix_from_value(value) is None


class TestResolveVariableValue:
    def test_resolves_direct_value(self):
        assert resolve_variable_value("ROW", {"row": "//tr"}) == "//tr"

    def test_follows_variable_chain(self):
        variables = {"chained": "${base}", "base": "//table//tr"}
        assert resolve_variable_value("CHAINED", variables) == "//table//tr"

    def test_unknown_name_is_unresolved(self):
        assert resolve_variable_value("NOPE", {"row": "//tr"}) is None

    def test_cyclic_chain_terminates(self):
        """A cycle must give up rather than recurse forever."""
        variables = {"a": "${b}", "b": "${a}"}
        assert resolve_variable_value("a", variables) is None


class TestCollectVariables:
    def test_collects_scalars_from_variables_table(self):
        code = """*** Variables ***
${ROW}          //table//tr
${NAME}         submitBtn
@{ITEMS}        one    two

*** Test Cases ***
Test
    Log    ${ROW}
"""
        from robot.api import get_model

        variables = collect_variables_from_model(get_model(code))

        assert variables["row"] == "//table//tr"
        assert variables["name"] == "submitBtn"
        # List variables have no single value and are not usable as locators.
        assert "items" not in variables

    def test_collects_set_variable_assignments(self):
        code = """*** Test Cases ***
Test
    ${dynamic} =    Set Variable    //div[@id='x']
    Log    ${dynamic}
"""
        from robot.api import get_model

        variables = collect_variables_from_model(get_model(code))

        assert variables["dynamic"] == "//div[@id='x']"

    def test_collects_across_imported_resources(self, tmp_path):
        """Cross-file resolution: the XPath lives in an imported resource."""
        (tmp_path / "vars.resource").write_text(
            "*** Variables ***\n${IMPORTED_ROW}    //table[@id='r']//tr\n"
        )
        suite = tmp_path / "suite.robot"
        suite.write_text(
            "*** Settings ***\nResource    vars.resource\n\n"
            "*** Test Cases ***\nTest\n    Log    ${IMPORTED_ROW}\n"
        )

        variables = collect_variables(suite)

        assert variables["importedrow"] == "//table[@id='r']//tr"

    def test_local_definition_wins_over_imported(self, tmp_path):
        (tmp_path / "vars.resource").write_text(
            "*** Variables ***\n${ROW}    //imported\n"
        )
        suite = tmp_path / "suite.robot"
        suite.write_text(
            "*** Settings ***\nResource    vars.resource\n\n"
            "*** Variables ***\n${ROW}    //local\n"
        )

        assert collect_variables(suite)["row"] == "//local"


class TestConvertSeleniumLocatorWithVariables:
    def test_xpath_valued_variable_gets_xpath_prefix(self):
        """The core bug: default prefix would have produced id=${ROW}."""
        result = convert_selenium_locator("${ROW}", variables={"row": "//table//tr"})
        assert result == "xpath=${ROW}"

    def test_indexed_xpath_variable_gets_xpath_prefix(self):
        """The parenthesised/indexed shape the manual cleanup pass missed."""
        result = convert_selenium_locator(
            "(${l_filename})[last()]", variables={"lfilename": "//span[@class='f']"}
        )
        assert result == "xpath=(${l_filename})[last()]"

    def test_plain_valued_variable_keeps_default_prefix(self):
        """Resolved and genuinely not XPath/CSS — the default prefix is correct."""
        result = convert_selenium_locator(
            "${BTN}", default_prefix="id", variables={"btn": "submitBtn"}
        )
        assert result == "id=${BTN}"

    def test_unresolvable_variable_is_emitted_bare(self):
        """Better to emit bare and let Browser library detect than to guess a
        prefix that silently never matches."""
        assert convert_selenium_locator("${RUNTIME}", variables={}) == "${RUNTIME}"

    def test_already_prefixed_value_is_not_double_prefixed(self):
        result = convert_selenium_locator("${LOC}", variables={"loc": "css=.thing"})
        assert result == "${LOC}"

    def test_composed_selector_is_left_to_default(self):
        """The variable is only a fragment here, so its value says nothing
        about the strategy of the whole selector."""
        result = convert_selenium_locator(
            "div.${CLS}", default_prefix="id", variables={"cls": "//nope"}
        )
        assert result == "id=div.${CLS}"

    def test_no_variables_map_still_converts_literals(self):
        assert convert_selenium_locator("submit_btn", default_prefix="id") == (
            "id=submit_btn"
        )


class TestRawXPathWithPredicate:
    """Regression: an XPath predicate contains '=', which made a raw XPath look
    already-Browser-formatted and pass through without its xpath= prefix."""

    @pytest.mark.parametrize(
        "locator",
        [
            "//div[@id='literal']",
            '//input[@name="q"]',
            "(//td[@class='c'])[1]",
        ],
    )
    def test_predicate_xpath_gets_prefix(self, locator):
        assert convert_selenium_locator(locator) == f"xpath={locator}"

    def test_genuinely_prefixed_locator_still_passes_through(self):
        assert convert_selenium_locator("id=button") == "id=button"
        assert convert_selenium_locator("css=.class") == "css=.class"


class TestEndToEndVariablePrefixing:
    def test_suite_with_resource_import(self, tmp_path):
        (tmp_path / "vars.resource").write_text(
            "*** Variables ***\n${IMPORTED_ROW}    //table[@id='results']//tr\n"
        )
        suite = tmp_path / "suite.robot"
        suite.write_text(
            "*** Settings ***\n"
            "Resource    vars.resource\n\n"
            "*** Variables ***\n"
            "${l_filename}    //span[@class='fname']\n"
            "${SUBMIT_ID}     submitBtn\n\n"
            "*** Test Cases ***\n"
            "Demo\n"
            "    Get Text         ${l_filename}\n"
            "    Get Text         (${l_filename})[last()]\n"
            "    Click Element    ${SUBMIT_ID}\n"
            "    Get Text         ${IMPORTED_ROW}\n"
            "    Get Text         ${UNKNOWN}\n"
        )

        result = RobotFrameworkTransformer().convert_file(suite)

        assert "Get Text    xpath=${l_filename}" in result
        assert "Get Text    xpath=(${l_filename})[last()]" in result
        assert (
            "Click    xpath=//*[(@id='${SUBMIT_ID}' or @name='${SUBMIT_ID}')]" in result
        )
        assert "Get Text    xpath=${IMPORTED_ROW}" in result
        assert "Get Text    ${UNKNOWN}" in result
        # The whole point: no XPath-valued variable may carry an id= prefix.
        assert "id=${l_filename}" not in result
        assert "id=${IMPORTED_ROW}" not in result

    def test_pipeline_path_resolves_imported_variables(self, tmp_path):
        """The CLI converts through ConversionPipeline, which passes content as
        a string — imported-resource variables must still resolve there, not
        only via convert_file()."""
        from portwright.pipeline.converter import ConversionPipeline

        (tmp_path / "vars.resource").write_text(
            "*** Variables ***\n${IMPORTED_ROW}    //table[@id='results']//tr\n"
        )
        suite = tmp_path / "suite.robot"
        suite.write_text(
            "*** Settings ***\nResource    vars.resource\n\n"
            "*** Test Cases ***\nDemo\n    Get Text    ${IMPORTED_ROW}\n"
        )

        result = ConversionPipeline().convert(suite.read_text(), file_path=suite)

        assert "Get Text    xpath=${IMPORTED_ROW}" in result.code

    def test_convert_code_without_path_does_not_crash(self):
        """No path means no import graph — local variables must still work."""
        code = (
            "*** Variables ***\n${ROW}    //tr\n\n"
            "*** Test Cases ***\nT\n    Get Text    ${ROW}\n"
        )

        result = RobotFrameworkTransformer().convert_code(code)

        assert "Get Text    xpath=${ROW}" in result
