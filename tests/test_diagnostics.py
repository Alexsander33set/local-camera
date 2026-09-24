import unittest
from unittest.mock import patch, MagicMock
from test_core import config
import diagnostics

class DiagnosticsTests(unittest.TestCase):
    def setUp(self):diagnostics.CACHE.clear()

    def test_open_port_does_not_claim_authentication(self):
        with patch('socket.create_connection', return_value=MagicMock()) as connect:
            result=diagnostics.check(config())
            self.assertEqual(result['code'],'port_open')
            self.assertIn('não valida a senha',result['message'])
            diagnostics.check(config())
            connect.assert_called_once_with((config()['host'],554),timeout=2)

    def test_distinguishes_connection_errors_without_returning_exception_text(self):
        for error,code in [(ConnectionRefusedError('secret'), 'refused'), (TimeoutError('secret'),'timeout'), (OSError('secret'),'unreachable')]:
            diagnostics.CACHE.clear()
            with patch('socket.create_connection', side_effect=error):
                result=diagnostics.check(config())
                self.assertEqual(result['code'],code)
                self.assertNotIn('secret',str(result))
