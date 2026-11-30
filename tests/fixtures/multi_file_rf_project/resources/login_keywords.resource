*** Settings ***
Documentation    Login-specific keywords
Resource         common.resource


*** Keywords ***
Login With Credentials
    [Arguments]    ${username}    ${password}
    Input Text Field    id:username    ${username}
    Input Text Field    id:password    ${password}
    Wait And Click    id:login-button

Verify Login Success
    Wait Until Element Is Visible    class:welcome-message    timeout=5s
    Element Text Should Be    class:welcome-message    Welcome!

Verify Login Failure
    Wait Until Element Is Visible    class:error-message    timeout=5s
    Element Should Contain    class:error-message    Invalid credentials
