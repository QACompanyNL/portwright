"""Cases the converter gets wrong today, and the planned step that fixes each.

The marks are strict: a fixed case fails until its line is removed.
KEYWORDS change what a step does or checks; MESSAGES only lose failure text.
In PAIRED, "-" is a false green and "+" a step or check that fails loudly.
"accepted:" marks a difference kept on purpose (docs/rf-mapping-review.md).
"""

KEYWORDS: dict[str, str] = {}

FORMS: dict[str, str] = {}

PAIRED: dict[str, str] = {
    "+ page contains in frame": "accepted: frames not searched (rf_frame_text where the file selects frames)",
    "- page not contains in frame": "accepted: frames not searched (rf_frame_text where the file selects frames)",
    "+ first of several": "accepted: Browser strict mode stays on (fails loudly)",
    "+ get missing attribute": "accepted: Get Attribute fails on a missing attribute (fails loudly)",
    "+ not contain hidden": "accepted: a hidden element's text is read (fails loudly)",
    "- list adds to selection": "accepted: Select Options By replaces a multi-select's selection",
}

MESSAGES: dict[str, str] = {}
