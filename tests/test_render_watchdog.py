import unittest
from unittest.mock import Mock, patch

import render_watchdog


class RenderWatchdogTests(unittest.TestCase):
    def test_websocket_request_target_omits_empty_query_marker(self):
        self.assertEqual(
            "/devtools/page/abc",
            render_watchdog.websocket_request_target("ws://127.0.0.1:9222/devtools/page/abc"),
        )

    def test_websocket_request_target_preserves_query(self):
        self.assertEqual(
            "/devtools/page/abc?token=123",
            render_watchdog.websocket_request_target(
                "ws://127.0.0.1:9222/devtools/page/abc?token=123"
            ),
        )

    def test_render_probe_accepts_visible_page_with_expected_background(self):
        page = Mock()
        page.call.return_value = {"result": {"value": True}}

        with patch.object(render_watchdog, "find_kiosk_page", return_value=page):
            self.assertTrue(render_watchdog.probe_rendered_page())

        arguments = page.call.call_args.args
        self.assertEqual("Runtime.evaluate", arguments[0])
        self.assertIn("document.visibilityState === 'visible'", arguments[1]["expression"])
        self.assertIn("rgb(6, 9, 14)", arguments[1]["expression"])

    def test_render_probe_rejects_page_with_incorrect_background(self):
        page = Mock()
        page.call.return_value = {"result": {"value": False}}

        with patch.object(render_watchdog, "find_kiosk_page", return_value=page):
            self.assertFalse(render_watchdog.probe_rendered_page())


if __name__ == "__main__":
    unittest.main()
