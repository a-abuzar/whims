import pytest
from unittest.mock import patch
from whatitmeans.clipboard import get_selected_text

@patch("whatitmeans.clipboard.pyperclip.paste")
@patch("whatitmeans.clipboard.pyperclip.copy")
@patch("whatitmeans.clipboard.keyboard.send")
@patch("whatitmeans.clipboard.time.sleep")
def test_get_selected_text_restores_clipboard(mock_sleep, mock_send, mock_copy, mock_paste):
    # Set up mock paste to return original first, then the new copied text
    mock_paste.side_effect = ["original_clipboard", "new_copied_text"]
    
    result = get_selected_text()
    
    assert result == "new_copied_text"
    
    # We expect copy to be called with "" (clear), then "original_clipboard" (restore)
    mock_copy.assert_any_call("")
    mock_copy.assert_any_call("original_clipboard")
    mock_send.assert_called_once_with("ctrl+c")
