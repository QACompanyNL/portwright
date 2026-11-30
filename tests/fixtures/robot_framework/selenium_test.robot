*** Settings ***
Library    SeleniumLibrary

*** Variables ***
${URL}            https://example.com
${BROWSER}        chrome
${USERNAME}       testuser
${PASSWORD}       secret123

*** Test Cases ***
Login Test
    [Documentation]    Test user login functionality
    [Tags]    smoke    login
    Open Browser    ${URL}    ${BROWSER}
    Input Text      id:username    ${USERNAME}
    Input Password  name:password    ${PASSWORD}
    Click Button    xpath://button[@id='submit']
    Title Should Be    Dashboard
    Element Should Be Visible    css:div.welcome
    Close Browser

Form Interaction Test
    [Documentation]    Test various form interactions
    Open Browser    ${URL}/form    chrome
    Input Text        id:email    test@example.com
    Select From List By Value    id:country    USA
    Select Checkbox    id:terms
    Double Click Element    css:button.submit
    Wait Until Element Is Visible    id:success-message
    Get Text    id:result
    Close Browser

Wait and Assert Test
    [Documentation]    Test wait and assertion keywords
    Open Browser    ${URL}    firefox
    Wait Until Page Contains Element    id:main-content
    Element Should Be Enabled    id:submit-btn
    Element Text Should Be    css:h1    Welcome
    Page Should Contain    Login successful
    Capture Page Screenshot
    Close Browser

*** Keywords ***
Custom Login
    [Arguments]    ${user}    ${pass}
    Input Text      id:username    ${user}
    Input Password  id:password    ${pass}
    Click Element   id:login-button
