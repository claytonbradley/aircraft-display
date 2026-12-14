import base64
import struct
import unittest
import zlib
from unittest.mock import Mock, patch

import render_watchdog


def png_chunk(kind, payload):
    checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def make_png(width, height, pixel_for):
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            rows.extend(pixel_for(x, y))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", header)
        + png_chunk(b"IDAT", zlib.compress(rows))
        + png_chunk(b"IEND", b"")
    )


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

    def test_uniform_white_screenshot_is_unhealthy(self):
        screenshot = make_png(320, 200, lambda _x, _y: (255, 255, 255))

        self.assertFalse(render_watchdog.screenshot_looks_rendered(screenshot))

    def test_white_screen_with_a_few_text_pixels_is_unhealthy(self):
        def mostly_white_pixel(x, y):
            if 20 <= x <= 80 and 30 <= y <= 34:
                return (20, 20, 20)
            return (255, 255, 255)

        screenshot = make_png(320, 200, mostly_white_pixel)

        self.assertFalse(render_watchdog.screenshot_looks_rendered(screenshot))

    def test_render_probe_checks_page_and_scaled_viewport_screenshot(self):
        def display_pixel(x, y):
            if 40 < x < 180 and 50 < y < 130:
                return (70 + x % 150, 70 + y % 120, 220)
            return (6, 9, 14)

        encoded_screenshot = base64.b64encode(
            make_png(320, 200, display_pixel)
        ).decode("ascii")
        page = Mock()
        page.call.side_effect = [
            {"result": {"value": True}},
            {"cssVisualViewport": {"clientWidth": 1280, "clientHeight": 720}},
            {"data": encoded_screenshot},
        ]

        with patch.object(render_watchdog, "find_kiosk_page", return_value=page):
            self.assertTrue(render_watchdog.probe_rendered_page())

        page.call.assert_any_call(
            "Page.captureScreenshot",
            {
                "format": "png",
                "fromSurface": True,
                "clip": {"x": 0, "y": 0, "width": 1280, "height": 720, "scale": 0.1},
            },
        )

    def test_varied_dark_display_screenshot_is_healthy(self):
        def display_pixel(x, y):
            if 40 < x < 180 and 50 < y < 130:
                return (70 + x % 150, 70 + y % 120, 220)
            return (6, 9, 14)

        screenshot = make_png(320, 200, display_pixel)

        self.assertTrue(render_watchdog.screenshot_looks_rendered(screenshot))


if __name__ == "__main__":
    unittest.main()
