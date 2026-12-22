"""Tests for safe clipboard capture."""

from unittest.mock import patch

from whims.clipboard import get_selected_text


@patch("whims.clipboard.get_clipboard_sequence_number", return_value=None)
@patch("whims.clipboard.release_modifier_keys")
@patch("whims.clipboard.pyperclip.paste")
@patch("whims.clipboard.pyperclip.copy")
@patch("whims.clipboard.keyboard.send")
@patch("whims.clipboard.time.sleep")
def test_get_selected_text_fallback_restores_clipboard(
    mock_sleep, mock_send, mock_copy, mock_paste, mock_release, _mock_seq
):
    mock_paste.side_effect = ["original_clipboard", "  new_copied_text  "]

    result = get_selected_text()

    assert result == "new_copied_text"
    mock_release.assert_called_once()
    mock_copy.assert_any_call("")
    mock_copy.assert_any_call("original_clipboard")
    mock_send.assert_called_once_with("ctrl+c")


@patch("whims.clipboard.get_clipboard_sequence_number", side_effect=[10, 10, 10])
@patch("whims.clipboard.release_modifier_keys")
@patch("whims.clipboard.pyperclip.paste", return_value="existing")
@patch("whims.clipboard.pyperclip.copy")
@patch("whims.clipboard.keyboard.send")
@patch("whims.clipboard.time.sleep")
@patch("whims.clipboard.time.monotonic", side_effect=[0.0, 0.05, 0.15, 0.5])
def test_unchanged_sequence_does_not_clobber_clipboard(
    _mock_mono, _mock_sleep, mock_send, mock_copy, _mock_paste, _mock_release, _mock_seq
):
    result = get_selected_text(timeout_s=0.2)

    assert result == ""
    mock_send.assert_called_once_with("ctrl+c")
    # Never wiped or overwritten when Ctrl+C did not change clipboard
    mock_copy.assert_not_called()


@patch("whims.clipboard.get_clipboard_sequence_number", side_effect=[10, 11])
@patch("whims.clipboard.release_modifier_keys")
@patch("whims.clipboard.pyperclip.paste", side_effect=["orig_text", "serendipity"])
@patch("whims.clipboard.pyperclip.copy")
@patch("whims.clipboard.keyboard.send")
@patch("whims.clipboard.time.sleep")
@patch("whims.clipboard.time.monotonic", side_effect=[0.0, 0.02])
def test_changed_sequence_reads_and_restores(
    _mock_mono, _mock_sleep, _mock_send, mock_copy, _mock_paste, _mock_release, _mock_seq
):
    result = get_selected_text(timeout_s=0.2)

    assert result == "serendipity"
    mock_copy.assert_called_once_with("orig_text")
