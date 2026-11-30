*** Settings ***
Documentation    Common keywords for all tests
Library          SeleniumLibrary


*** Keywords ***
Open Browser To URL
    [Arguments]    ${url}    ${browser}=chrome
    Open Browser    ${url}    ${browser}
    Set Window Size    1920    1080

Close Test Browser
    Close Browser

Wait And Click
    [Arguments]    ${locator}
    Wait Until Element Is Visible    ${locator}    timeout=10s
    Click Element    ${locator}

Input Text Field
    [Arguments]    ${locator}    ${text}
    Wait Until Element Is Visible    ${locator}    timeout=10s
    Input Text    ${locator}    ${text}
