*** Settings ***
Documentation    Login tests using shared keywords
Resource         resources/common.resource
Resource         resources/login_keywords.resource


*** Test Cases ***
Successful Login
    [Documentation]    Test login with valid credentials
    Open Browser To URL    https://example.com/login    chrome
    Login With Credentials    testuser    password123
    Verify Login Success
    Close Test Browser

Failed Login
    [Documentation]    Test login with invalid credentials
    Open Browser To URL    https://example.com/login    chrome
    Login With Credentials    invalid    wrongpass
    Verify Login Failure
    Close Test Browser
