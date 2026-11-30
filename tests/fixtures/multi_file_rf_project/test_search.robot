*** Settings ***
Documentation    Search tests using shared keywords
Resource         resources/common.resource


*** Test Cases ***
Search For Product
    [Documentation]    Test product search functionality
    Open Browser To URL    https://example.com/search    chrome
    Input Text Field    name:q    selenium testing
    Wait And Click    id:search-button
    Wait Until Element Is Visible    class:search-results    timeout=10s
    Element Should Be Visible    class:search-results
    Close Test Browser
