#!/usr/bin/env python3
"""Check that Chromium has a loaded, visibly rendered Aircraft Display page."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import urllib.request
import zlib
from dataclasses import dataclass


@dataclass(frozen=True)
class PngImage:
    width: int
    height: int
    pixels: bytes
    channels: int


def read_png(payload: bytes) -> PngImage:
    if payload[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("screenshot is not a PNG")
    offset = 8
    compressed = bytearray()
    width = height = bit_depth = color_type = interlace = None
    while offset + 12 <= len(payload):
        length = struct.unpack(">I", payload[offset : offset + 4])[0]
        kind = payload[offset + 4 : offset + 8]
        data = payload[offset + 8 : offset + 8 + length]
        offset += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", data
            )
        elif kind == b"IDAT":
            compressed.extend(data)
        elif kind == b"IEND":
            break
    if not width or not height or bit_depth != 8 or color_type not in (2, 6) or interlace:
        raise ValueError("unsupported screenshot PNG format")
    channels = 3 if color_type == 2 else 4
    stride = width * channels
    raw = zlib.decompress(compressed)
    pixels = bytearray(height * stride)
    source_offset = 0
    for row in range(height):
        filter_type = raw[source_offset]
        source_offset += 1
        row_start = row * stride
        for column in range(stride):
            value = raw[source_offset + column]
            left = pixels[row_start + column - channels] if column >= channels else 0
            above = pixels[row_start + column - stride] if row else 0
            upper_left = (
                pixels[row_start + column - stride - channels]
                if row and column >= channels
                else 0
            )
            if filter_type == 1:
                value += left
            elif filter_type == 2:
                value += above
            elif filter_type == 3:
                value += (left + above) // 2
            elif filter_type == 4:
                base = left + above - upper_left
                left_distance = abs(base - left)
                above_distance = abs(base - above)
                corner_distance = abs(base - upper_left)
                predictor = (
                    left
                    if left_distance <= above_distance and left_distance <= corner_distance
                    else above
                    if above_distance <= corner_distance
                    else upper_left
                )
                value += predictor
            elif filter_type != 0:
                raise ValueError("unsupported screenshot PNG filter")
            pixels[row_start + column] = value & 0xFF
        source_offset += stride
    return PngImage(width, height, bytes(pixels), channels)


def screenshot_looks_rendered(payload: bytes) -> bool:
    image = read_png(payload)
    sampled_colors: set[tuple[int, int, int]] = set()
    brightness_values: list[int] = []
    white_pixels = 0
    for grid_y in range(25):
        y = (grid_y * (image.height - 1)) // 24
        for grid_x in range(41):
            x = (grid_x * (image.width - 1)) // 40
            position = (y * image.width + x) * image.channels
            red, green, blue = image.pixels[position : position + 3]
            sampled_colors.add((red, green, blue))
            white_pixels += red >= 245 and green >= 245 and blue >= 245
            brightness_values.append((red * 299 + green * 587 + blue * 114) // 1000)
    white_ratio = white_pixels / len(brightness_values)
    return (
        white_ratio < 0.95
        and len(sampled_colors) >= 8
        and max(brightness_values) - min(brightness_values) >= 24
    )


def websocket_frame(payload: bytes, opcode: int = 1) -> bytes:
    mask = os.urandom(4)
    length = len(payload)
    if length < 126:
        header = bytes((0x80 | opcode, 0x80 | length))
    elif length <= 65535:
        header = bytes((0x80 | opcode, 0x80 | 126)) + struct.pack(">H", length)
    else:
        header = bytes((0x80 | opcode, 0x80 | 127)) + struct.pack(">Q", length)
    masked_payload = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
    return header + mask + masked_payload


def receive_exact(connection: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise OSError("Chromium DevTools connection closed")
        data.extend(chunk)
    return bytes(data)


def receive_websocket_message(connection: socket.socket) -> str:
    while True:
        first, second = receive_exact(connection, 2)
        opcode = first & 0x0F
        length = second & 0x7F
        if length == 126:
            length = struct.unpack(">H", receive_exact(connection, 2))[0]
        elif length == 127:
            length = struct.unpack(">Q", receive_exact(connection, 8))[0]
        mask = receive_exact(connection, 4) if second & 0x80 else b""
        payload = receive_exact(connection, length)
        if mask:
            payload = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
        if opcode == 9:
            connection.sendall(websocket_frame(payload, opcode=10))
        elif opcode == 1:
            return payload.decode("utf-8")
        elif opcode == 8:
            raise OSError("Chromium DevTools closed the connection")


def websocket_request_target(websocket_url: str) -> str:
    from urllib.parse import urlsplit

    url = urlsplit(websocket_url)
    return url.path + (f"?{url.query}" if url.query else "")


class DevToolsPage:
    def __init__(self, websocket_url: str, timeout_seconds: float = 5):
        self.websocket_url = websocket_url
        self.timeout_seconds = timeout_seconds
        self.next_id = 0

    def _connect(self) -> socket.socket:
        from urllib.parse import urlsplit
        url = urlsplit(self.websocket_url)
        request_target = websocket_request_target(self.websocket_url)
        connection = socket.create_connection((url.hostname, url.port), self.timeout_seconds)
        connection.settimeout(self.timeout_seconds)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {request_target} HTTP/1.1\r\n"
            f"Host: {url.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
            "Origin: http://localhost\r\n\r\n"
        )
        connection.sendall(request.encode("ascii"))
        response = bytearray()
        while not response.endswith(b"\r\n\r\n"):
            chunk = connection.recv(1)
            if not chunk or len(response) > 8192:
                connection.close()
                raise OSError("invalid Chromium DevTools handshake")
            response.extend(chunk)
        if not response.startswith(b"HTTP/1.1 101"):
            connection.close()
            raise OSError("Chromium rejected the DevTools connection")
        headers = response.decode("ascii").split("\r\n")
        accept_header = next(
            (line.split(":", 1)[1].strip() for line in headers if line.lower().startswith("sec-websocket-accept:")),
            "",
        )
        expected_accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        if accept_header != expected_accept:
            connection.close()
            raise OSError("Chromium DevTools handshake verification failed")
        return connection

    def call(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        command_id = self.next_id
        with self._connect() as connection:
            command = json.dumps({"id": command_id, "method": method, "params": params or {}})
            connection.sendall(websocket_frame(command.encode("utf-8")))
            while True:
                response = json.loads(receive_websocket_message(connection))
                if response.get("id") == command_id:
                    if "error" in response:
                        raise OSError(response["error"].get("message", "DevTools error"))
                    return response.get("result", {})


def find_kiosk_page(debug_url: str, timeout_seconds: float = 5) -> DevToolsPage:
    with urllib.request.urlopen(debug_url, timeout=timeout_seconds) as response:
        pages = json.load(response)
    for page in pages:
        if page.get("type") == "page" and page.get("url", "").startswith(
            "http://127.0.0.1:8765/"
        ):
            return DevToolsPage(page["webSocketDebuggerUrl"], timeout_seconds)
    raise OSError("kiosk page is not open in Chromium")


def probe_rendered_page(debug_url: str = "http://127.0.0.1:9222/json") -> bool:
    page = find_kiosk_page(debug_url)
    evaluation = page.call(
        "Runtime.evaluate",
        {
            "expression": "document.readyState === 'complete' && "
            "!!(document.querySelector('#flights') || document.querySelector('#tracked-cards'))",
            "returnByValue": True,
        },
    )
    if not evaluation.get("result", {}).get("value"):
        return False
    layout = page.call("Page.getLayoutMetrics")
    viewport = layout.get("cssVisualViewport", layout.get("visualViewport", {}))
    width = int(viewport.get("clientWidth", 0))
    height = int(viewport.get("clientHeight", 0))
    if width < 1 or height < 1:
        return False
    screenshot = page.call(
        "Page.captureScreenshot",
        {
            "format": "png",
            "fromSurface": True,
            "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 0.1},
        },
    )
    return screenshot_looks_rendered(base64.b64decode(screenshot["data"]))
