"""
Cleanup mappings for Selenium to Playwright conversion.

Defines patterns that should be removed or significantly modified
during the conversion process.
"""

import re

# Selenium imports that should be completely removed
IMPORTS_TO_REMOVE = {
    "time",  # time.sleep() not needed with auto-waiting
    "selenium.webdriver.support.ui",  # WebDriverWait not needed
    "selenium.webdriver.support",  # expected_conditions not needed
    "selenium.webdriver.common.keys",  # Keys class not needed for basic text input
    "selenium.webdriver.chrome.service",  # Service not needed
    "selenium.webdriver.firefox.service",  # Service not needed
    "selenium.webdriver.chrome.options",  # Options handled differently
    "selenium.webdriver.firefox.options",  # Options handled differently
    "webdriver_manager",  # Driver management not needed
}

# Function calls that should be removed entirely
FUNCTION_CALLS_TO_REMOVE = {
    "time.sleep",  # Remove - Playwright auto-waits
    "WebDriverWait",  # Remove - Playwright auto-waits
    "expected_conditions",  # Remove - Playwright auto-waits
    "ChromeDriverManager",  # Remove - not needed
    "GeckoDriverManager",  # Remove - not needed
    "Service",  # Remove - not needed
}

# Method calls on objects that should be removed
OBJECT_METHODS_TO_REMOVE = {
    # Driver methods
    "implicitly_wait",  # Remove - Playwright auto-waits
    "maximize_window",  # Remove - Playwright handles window sizing
    "minimize_window",  # Remove - rarely needed
    "set_window_size",  # Remove - use viewport in launch()
    "set_window_position",  # Remove - not commonly needed
    # Frame switching methods
    "default_content",  # Remove - Playwright frame switching is implicit
    # NOTE: "until"/"until_not" (WebDriverWait) are handled explicitly by
    # CallVisitor, which converts recognized conditions to locator/wait_for
    # calls and leaves a TODO for unrecognized ones — not blanket-removed here.
}

# Variable assignments that should be removed
VARIABLE_PATTERNS_TO_REMOVE = [
    r".*_options\s*=\s*Options\(\)",  # chrome_options = Options()
    r".*service\s*=\s*Service\(",  # service = Service(...)
    r".*wait\s*=\s*WebDriverWait\(",  # wait = WebDriverWait(...)
    r".*driver_manager\s*=.*Manager\(",  # driver_manager = ChromeDriverManager()
]

# Class instantiations to transform
CLASS_INSTANTIATION_MAPPINGS = {
    # Browser instantiations → Playwright setup
    "webdriver.Chrome": "sync_playwright().chromium.launch",
    "webdriver.Firefox": "sync_playwright().firefox.launch",
    "webdriver.Safari": "sync_playwright().webkit.launch",
    "webdriver.Edge": "sync_playwright().chromium.launch",  # Edge uses Chromium
}

# Setup/teardown method transformations
SETUP_TEARDOWN_MAPPINGS = {
    "setup_method": "setup_playwright",
    "setUp": "setup_playwright",
    "teardown_method": "teardown_playwright",
    "tearDown": "teardown_playwright",
}


def should_remove_import_statement(import_module: str) -> bool:
    """Check if an import statement should be completely removed."""
    return any(
        import_module.startswith(remove_pattern) for remove_pattern in IMPORTS_TO_REMOVE
    )


def should_remove_function_call(function_name: str) -> bool:
    """Check if a function call should be completely removed."""
    return function_name in FUNCTION_CALLS_TO_REMOVE


def should_remove_method_call(method_name: str) -> bool:
    """Check if a method call should be completely removed."""
    return method_name in OBJECT_METHODS_TO_REMOVE


def should_remove_variable_assignment(assignment_line: str) -> bool:
    """Check if a variable assignment should be removed based on patterns."""
    for pattern in VARIABLE_PATTERNS_TO_REMOVE:
        if re.match(pattern, assignment_line.strip()):
            return True
    return False


def get_playwright_class_instantiation(selenium_class: str) -> str | None:
    """Get the Playwright equivalent for a Selenium class instantiation."""
    return CLASS_INSTANTIATION_MAPPINGS.get(selenium_class)


def get_playwright_setup_method(selenium_method: str) -> str | None:
    """Get the Playwright equivalent for setup/teardown methods."""
    return SETUP_TEARDOWN_MAPPINGS.get(selenium_method)


# Common Selenium anti-patterns that should be cleaned up
CLEANUP_SUGGESTIONS = {
    "time.sleep": "Remove time.sleep() - Playwright auto-waits for elements",
    "implicitly_wait": "Remove implicitly_wait() - Playwright has built-in waiting",
    "WebDriverWait": "Remove WebDriverWait - Playwright auto-waits",
    "expected_conditions": "Remove expected_conditions - Playwright auto-waits",
    "ActionChains": "Replace ActionChains with page.mouse and page.keyboard",
    "Select": "Replace Select dropdown with page.locator().select_option()",
    "switch_to.frame": "Replace with page.frame_locator()",
    "switch_to.window": "Replace with page/context management",
}
