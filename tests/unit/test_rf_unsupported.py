"""
Unit tests for Robot Framework unsupported keywords handling.
"""

from portwright.rf_engine.unsupported import (
    UnsupportedKeyword,
    create_commented_keyword,
    get_unsupported_reason,
    is_unsupported,
)


class TestUnsupportedKeywords:
    """Test unsupported keyword detection and formatting."""

    def test_is_unsupported_frame_keywords(self):
        """Frame *assertions* have no equivalent and stay unsupported."""
        assert is_unsupported("Current Frame Should Contain")
        assert is_unsupported("Frame Should Contain")

    def test_frame_switching_is_not_unsupported(self):
        """Select/Unselect Frame are consumed by the frame-piercing pass — they
        become a '>>>' prefix on the enclosed locators rather than a TODO."""
        assert not is_unsupported("Select Frame")
        assert not is_unsupported("Unselect Frame")

    def test_is_unsupported_alert_keywords(self):
        """Test alert handling keywords are detected as unsupported."""
        assert is_unsupported("Alert Should Be Present")
        assert is_unsupported("Handle Alert")

    def test_is_unsupported_window_keywords(self):
        """Test window management keywords are detected as unsupported."""
        assert is_unsupported("Switch Window")
        assert is_unsupported("Close Window")

    def test_is_unsupported_mouse_down(self):
        """Test a mouse keyword is detected as unsupported."""
        assert is_unsupported("Mouse Down")

    def test_is_supported_keyword(self):
        """Test that supported keywords return False."""
        assert not is_unsupported("Click Element")
        assert not is_unsupported("Input Text")
        assert not is_unsupported("Open Browser")

    def test_get_unsupported_reason_frame(self):
        """Test getting reason for frame keywords."""
        reason = get_unsupported_reason("Current Frame Should Contain")
        assert "Frame" in reason
        assert "Playwright" in reason

    def test_get_unsupported_reason_alert(self):
        """Test getting reason for alert keywords."""
        reason = get_unsupported_reason("Handle Alert")
        assert "Handle Future Dialogs" in reason

    def test_get_unsupported_reason_window(self):
        """Test getting reason for window keywords."""
        reason = get_unsupported_reason("Switch Window")
        assert "Switch Page" in reason

    def test_create_commented_keyword(self):
        """Test creating commented keyword with explanation."""
        result = create_commented_keyword(
            "Select Frame", ["id:mainframe"], "Frame handling differs"
        )

        assert "TODO: Manual conversion required" in result
        assert "Select Frame" in result
        assert "id:mainframe" in result
        assert "Frame handling differs" in result

    def test_unsupported_keyword_dataclass(self):
        """Test UnsupportedKeyword dataclass."""
        kw = UnsupportedKeyword(
            keyword="Select Frame",
            reason="Frame handling differs",
            original_line="Select Frame    id:mainframe",
        )

        assert kw.keyword == "Select Frame"
        assert kw.reason == "Frame handling differs"
        assert kw.original_line == "Select Frame    id:mainframe"
