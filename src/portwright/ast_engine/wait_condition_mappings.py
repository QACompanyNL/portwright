"""Selenium expected_conditions → Playwright wait/locator mappings.

Only conditions that take a `(By.STRATEGY, "value")` locator tuple as their first
argument are handled deterministically here; Playwright auto-waits on locator
actions, so most of these collapse to "just return the locator".
"""

# EC functions that resolve to a single located element — the wait becomes
# redundant once we return the underlying locator, since Playwright auto-waits
# on the next action performed against it.
EC_SINGLE_LOCATOR_FUNCTIONS = {
    "presence_of_element_located",
    "visibility_of_element_located",
    "element_to_be_clickable",
}

# EC functions that resolve to a list of located elements.
EC_ALL_LOCATOR_FUNCTIONS = {
    "presence_of_all_elements_located",
    "visibility_of_all_elements_located",
}

# EC functions that wait for an element to disappear/detach.
EC_HIDDEN_LOCATOR_FUNCTIONS = {
    "invisibility_of_element_located",
}
