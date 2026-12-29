import json
import subprocess
import unittest
from unittest.mock import patch

# Add src to path
from logic.system import SystemMonitor


class TestSystemLogs(unittest.TestCase):
    def setUp(self):
        self.sm = SystemMonitor()

    @patch('subprocess.run')
    def test_get_recent_logs_success(self, mock_run):
        # Mock journalctl output
        mock_entry = {
            'PRIORITY': '3',
            '__REALTIME_TIMESTAMP': '1700000000000000',
            'SYSLOG_IDENTIFIER': 'test-service',
            'MESSAGE': 'This is a test log message that is quite long to test truncation limits.'
        }
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = json.dumps(mock_entry)

        logs = self.sm.get_recent_logs(count=1)

        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]['level'], 'ERROR')
        self.assertEqual(logs[0]['source'], 'test-service')
        self.assertEqual(logs[0]['message'], mock_entry['MESSAGE'])

    @patch('subprocess.run')
    def test_get_recent_logs_truncation(self, mock_run):
        # Mock journalctl output with very long source and message
        long_source = 'a' * 100
        long_message = 'b' * 1000
        mock_entry = {
            'PRIORITY': '6',
            '__REALTIME_TIMESTAMP': '1700000000000000',
            'SYSLOG_IDENTIFIER': long_source,
            'MESSAGE': long_message
        }
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = json.dumps(mock_entry)

        logs = self.sm.get_recent_logs(count=1)

        self.assertEqual(len(logs), 1)
        # Source should be truncated to 30
        self.assertEqual(len(logs[0]['source']), 30)
        # Message should be truncated to 500
        self.assertEqual(len(logs[0]['message']), 500)

    @patch('subprocess.run')
    def test_get_recent_logs_failure(self, mock_run):
        # Mock subprocess failure
        mock_run.side_effect = subprocess.SubprocessError("Subprocess error")

        logs = self.sm.get_recent_logs(count=1)

        # Should return a default entry
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]['message'], 'No recent logs found')
