"""Selenium Keys → Playwright key name mappings."""

SELENIUM_KEYS_TO_PLAYWRIGHT: dict[str, str] = {
    "ARROW_LEFT": "ArrowLeft",
    "LEFT": "ArrowLeft",
    "ARROW_RIGHT": "ArrowRight",
    "RIGHT": "ArrowRight",
    "ARROW_UP": "ArrowUp",
    "UP": "ArrowUp",
    "ARROW_DOWN": "ArrowDown",
    "DOWN": "ArrowDown",
    "RETURN": "Enter",
    "ENTER": "Enter",
    "TAB": "Tab",
    "ESCAPE": "Escape",
    "ESC": "Escape",
    "BACKSPACE": "Backspace",
    "BACK_SPACE": "Backspace",
    "DELETE": "Delete",
    "DEL": "Delete",
    "SPACE": "Space",
    "HOME": "Home",
    "END": "End",
    "PAGE_UP": "PageUp",
    "PAGEUP": "PageUp",
    "PAGE_DOWN": "PageDown",
    "PAGEDOWN": "PageDown",
    "INSERT": "Insert",
    "F1": "F1",
    "F2": "F2",
    "F3": "F3",
    "F4": "F4",
    "F5": "F5",
    "F6": "F6",
    "F7": "F7",
    "F8": "F8",
    "F9": "F9",
    "F10": "F10",
    "F11": "F11",
    "F12": "F12",
    "SHIFT": "Shift",
    "LEFT_SHIFT": "ShiftLeft",
    "RIGHT_SHIFT": "ShiftRight",
    "CONTROL": "Control",
    "CTRL": "Control",
    "LEFT_CONTROL": "ControlLeft",
    "RIGHT_CONTROL": "ControlRight",
    "ALT": "Alt",
    "LEFT_ALT": "AltLeft",
    "RIGHT_ALT": "AltRight",
    "COMMAND": "Meta",
    "META": "Meta",
    "EQUALS": "Equal",
    "ADD": "Plus",
    "SUBTRACT": "Minus",
}


def convert_key_name(key_attr: str) -> str | None:
    """Convert a Selenium Keys attribute name to a Playwright key name.

    Returns None if the key is not known.
    """
    return SELENIUM_KEYS_TO_PLAYWRIGHT.get(key_attr.upper())
