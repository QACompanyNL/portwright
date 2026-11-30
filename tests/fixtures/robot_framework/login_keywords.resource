*** Settings ***
Library    SeleniumLibrary
Documentation    Reusable keywords for login functionality

*** Keywords ***
Login As User
    [Documentation]    Login with provided credentials
    [Arguments]    ${username}    ${password}
    Open Browser    https://app.example.com    chrome
    Input Text      id:user    ${username}
    Input Password  id:pass    ${password}
    Click Button    id:login
    Wait Until Page Contains Element    id:dashboard

Logout
    [Documentation]    Log out the current user
    Click Element    id:logout-link
    Wait Until Page Contains    Login
    Close Browser

Fill Registration Form
    [Arguments]    ${email}    ${name}
    Input Text         id:email    ${email}
    Input Text         name:fullname    ${name}
    Select From List By Label    id:country    United States
    Select Checkbox    xpath://input[@name='newsletter']
    Click Button       css:button[type="submit"]
