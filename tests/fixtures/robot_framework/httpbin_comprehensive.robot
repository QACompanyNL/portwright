*** Settings ***
Documentation    Comprehensive test suite using httpbin.org to demonstrate SeleniumLibrary keyword coverage
Library          SeleniumLibrary
Suite Setup      Open Test Browser
Suite Teardown   Close All Browsers

*** Variables ***
${BASE_URL}      https://httpbin.org
${BROWSER}       chrome
${DELAY}         1

*** Test Cases ***
Test Form Submission
    [Documentation]    Test various form input keywords using httpbin's forms
    [Tags]    forms    input
    Go To    ${BASE_URL}/forms/post
    
    # Text input keywords
    Input Text    name:custname    John Doe
    Input Text    name:custtel    555-1234
    Input Text    name:custemail    john@example.com
    Input Text    css:textarea[name="comments"]    This is a test comment
    
    # Radio button selection (httpbin.org uses radio buttons for pizza size, not dropdown)
    Select Radio Button    size    large
    
    # Checkbox selection (httpbin.org uses checkboxes for toppings, not dropdown)
    Select Checkbox    xpath://input[@name='topping' and @value='bacon']
    Select Checkbox    xpath://input[@name='topping' and @value='cheese']
    
    # Note: httpbin.org/forms/post doesn't have 'terms' checkbox or 'custtype' radio buttons
    # Using existing toppings instead for additional checkbox tests
    Select Checkbox    xpath://input[@name='topping' and @value='onion']
    
    # Button click - httpbin.org button doesn't have type='submit' attribute
    Click Button    xpath://button[contains(text(), 'Submit')]
    
    # Verify submission - httpbin.org/post returns JSON response
    ${url}=    Get Location
    Should Contain    ${url}    /post

Test Navigation Keywords
    [Documentation]    Test browser navigation keywords
    [Tags]    navigation
    Go To    ${BASE_URL}/html
    ${url}=    Get Location
    Should Contain    ${url}    /html
    
    # httpbin.org/html doesn't have a <title> tag, so Get Title returns empty string
    # Skip title assertion and test navigation instead
    
    Go To    ${BASE_URL}/links/10
    Go Back
    ${current_url}=    Get Location
    Should Contain    ${current_url}    /html
    
    Reload Page
    Page Should Contain    Moby-Dick

Test Element Visibility And State
    [Documentation]    Test element visibility and state checking keywords
    [Tags]    assertions    wait
    Go To    ${BASE_URL}/html
    
    # Visibility checks
    Element Should Be Visible    css:h1
    Element Should Be Visible    xpath://p[1]
    
    # Text assertions
    Element Text Should Be    css:h1    Herman Melville - Moby-Dick
    Page Should Contain Element    css:p
    # httpbin.org/html contains text about a blacksmith - use Page Should Contain which is more flexible
    Page Should Contain    blacksmith
    
    # Wait keywords
    Wait Until Page Contains Element    css:body
    Wait Until Element Is Visible    css:h1
    # Use Wait Until Page Contains Element instead of Wait Until Page Contains for better compatibility
    Wait Until Page Contains Element    xpath://p[contains(., 'blacksmith')]

Test Click Actions
    [Documentation]    Test various click-related keywords
    [Tags]    clicks    actions
    Go To    ${BASE_URL}/links/19
    
    # httpbin.org/links/20 creates links numbered 1-19 (0 is plain text, not a link)
    # Clicking link "1" navigates to /links/19/1 (shows links 0, 2-19)
    Click Element    xpath://a[text()='1']
    ${url}=    Get Location
    Should Contain    ${url}    /links/19/1
    Go Back
    
    Click Element    xpath://a[1]
    Go Back
    
    # Double click
    Double Click Element    xpath://a[1]
    Go Back

Test Get Element Attributes
    [Documentation]    Test keywords for getting element properties
    [Tags]    attributes    getters
    Go To    ${BASE_URL}/html
    
    # Get text content
    ${heading}=    Get Text    css:h1
    Should Contain    ${heading}    Herman Melville
    
    # Get element attributes
    ${tag}=    Get Element Attribute    css:h1    tagName
    Should Be Equal    ${tag}    H1
    
    # Get element count
    ${link_count}=    Get Element Count    css:a
    Should Be True    ${link_count} >= 0

Test Input Field Operations
    [Documentation]    Test input field manipulation keywords
    [Tags]    input    forms
    Go To    ${BASE_URL}/forms/post
    
    # Input and clear
    Input Text    name:custname    Initial Text
    ${value}=    Get Value    name:custname
    Should Be Equal    ${value}    Initial Text
    
    Clear Element Text    name:custname
    ${cleared}=    Get Value    name:custname
    Should Be Equal    ${cleared}    ${EMPTY}
    
    # Password input (masked)
    Input Password    name:custtel    secret123
    
    # Press keys
    Input Text    name:custname    Test
    Press Keys    name:custname    ARROW_LEFT    ARROW_LEFT

Test Mouse Actions
    [Documentation]    Test mouse interaction keywords
    [Tags]    mouse    hover
    Go To    ${BASE_URL}/html
    
    # Hover over element
    Mouse Over    css:h1
    
    # Click at specific element
    Click Element    css:body

Test Screenshot Capture
    [Documentation]    Test screenshot keywords
    [Tags]    screenshot
    Go To    ${BASE_URL}/html
    
    Capture Page Screenshot    httpbin_page.png
    Capture Element Screenshot    css:h1    httpbin_heading.png

Test Checkbox And Radio Operations
    [Documentation]    Test checkbox and radio button keywords
    [Tags]    checkbox    radio
    Go To    ${BASE_URL}/forms/post
    
    # Checkbox operations - using actual toppings checkboxes from httpbin.org
    Select Checkbox    xpath://input[@name='topping' and @value='bacon']
    Checkbox Should Be Selected    xpath://input[@name='topping' and @value='bacon']
    
    Unselect Checkbox    xpath://input[@name='topping' and @value='bacon']
    Checkbox Should Not Be Selected    xpath://input[@name='topping' and @value='bacon']
    
    # Radio button operations - using actual 'size' radio buttons from httpbin.org
    Select Radio Button    size    small
    Radio Button Should Be Set To    size    small

Test Complex Waits
    [Documentation]    Test various wait conditions
    [Tags]    wait    timeout
    Go To    ${BASE_URL}/delay/2
    
    Wait Until Page Contains Element    css:body    timeout=5s
    Wait Until Element Is Visible    css:body    timeout=5s
    Page Should Contain    origin

Test JavaScript Execution
    [Documentation]    Test JavaScript execution keywords
    [Tags]    javascript
    Go To    ${BASE_URL}/html
    
    # Execute JavaScript
    Execute JavaScript    window.scrollTo(0, document.body.scrollHeight)
    Execute JavaScript    document.querySelector('h1').style.color = 'red'
    
    # Use a JavaScript expression that returns a known value
    ${result}=    Execute JavaScript    return document.querySelector('h1').textContent
    Should Contain    ${result}    Herman Melville

Test Browser Window Management
    [Documentation]    Test window/tab management keywords (will be unsupported)
    [Tags]    window    unsupported
    Go To    ${BASE_URL}/html
    
    # These will be commented out as unsupported in conversion
    ${handles}=    Get Window Handles
    ${current}=    Get Window Identifiers

*** Keywords ***
Open Test Browser
    [Documentation]    Opens browser with specific configuration
    Open Browser    ${BASE_URL}    ${BROWSER}
    Maximize Browser Window
    Set Selenium Speed    ${DELAY}

Custom Form Fill
    [Arguments]    ${name}    ${email}    ${phone}
    [Documentation]    Reusable keyword for form filling
    Input Text    name:custname    ${name}
    Input Text    name:custemail    ${email}
    Input Text    name:custtel    ${phone}
    # Note: httpbin.org doesn't have 'terms' checkbox - using 'topping' instead
    Select Checkbox    xpath://input[@name='topping' and @value='bacon']

Verify Page Loaded
    [Arguments]    ${expected_text}
    [Documentation]    Verify page loaded successfully
    Wait Until Page Contains    ${expected_text}    timeout=10s
    Element Should Be Visible    css:body

Test Dropdown Selection
    [Documentation]    Test actual dropdown/select elements (using constructed example)
    [Tags]    dropdown    select
    # Note: httpbin.org doesn't have native dropdowns, so this tests the conversion mapping
    # In real usage, these would work with actual <select> elements
    Go To    ${BASE_URL}/html
    
    # These keywords convert to Browser library's Select Options By
    # Only use these with actual <select> elements, not radio buttons or checkboxes!
    # Select From List By Label    id:country    United States
    # Select From List By Value    id:language    en
    # Select From List By Index    id:timezone    0
    
    # For demonstration: verify page loaded
    Get Text    css=h1    ==    Herman Melville - Moby-Dick

