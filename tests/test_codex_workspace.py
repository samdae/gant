import tempfile
import unittest
from unittest.mock import Mock, patch

from tradingagents.llm_clients import codex_client


def windows_lock(code):
    error = PermissionError("working directory is busy")
    error.winerror = code
    return error


class CodexWorkspaceTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(patch.object(codex_client, "TemporaryDirectory")).return_value
        workspace.name = tempfile.gettempdir()
        self.cleanup = workspace.cleanup
        self.sleep = self.enterContext(patch.object(codex_client, "sleep"))
        sdk = self.enterContext(patch.object(codex_client, "Codex"))
        client = sdk.return_value.__enter__.return_value
        client.account.return_value.account.root.type = "chatgpt"
        self.run_turn = client.thread_start.return_value.run
        self.run_turn.return_value = Mock(status=Mock(value="completed"), final_response="reply")

    def test_transient_lock_only_retries_removal(self):
        self.cleanup.side_effect = [windows_lock(32), windows_lock(5), None]
        self.assertEqual(codex_client.ChatCodex().invoke("prompt").content, "reply")
        self.run_turn.assert_called_once()
        self.assertEqual(self.cleanup.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_persistent_lock_preserves_answer_and_original_turn_error(self):
        self.cleanup.side_effect = windows_lock(32)
        with self.assertLogs(codex_client.logger, level="WARNING"):
            self.assertEqual(codex_client.ChatCodex().invoke("prompt").content, "reply")
        self.assertEqual(self.cleanup.call_count, 4)
        self.run_turn.side_effect = RuntimeError("model unavailable")
        with self.assertLogs(codex_client.logger, level="WARNING"):
            with self.assertRaisesRegex(RuntimeError, "model unavailable"):
                codex_client.ChatCodex().invoke("prompt")
        self.assertEqual(self.run_turn.call_count, 2)

    def test_sdk_permission_error_is_not_a_cleanup_retry(self):
        self.run_turn.side_effect = windows_lock(5)
        with self.assertRaises(PermissionError):
            codex_client.ChatCodex().invoke("prompt")
        self.run_turn.assert_called_once()
        self.cleanup.assert_called_once()
        self.sleep.assert_not_called()
