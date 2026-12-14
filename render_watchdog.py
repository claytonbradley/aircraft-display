#!/usr/bin/env python3
"""Check Chromium's kiosk page without capturing or forcing a screen redraw."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import urllib.request
from urllib.parse import urlsplit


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
    url = urlsplit(websocket_url)
    return url.path + (f"?{url.query}" if url.query else "")


class DevToolsPage:
    def __init__(self, websocket_url: str, timeout_seconds: float = 5):
        self.websocket_url = websocket_url
        self.timeout_seconds = timeout_seconds
        self.next_id = 0

    def _connect(self) -> socket.socket:
        url = urlsplit(self.websocket_url)
        connection = socket.create_connection((url.hostname, url.port), self.timeout_seconds)
        connection.settimeout(self.timeout_seconds)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {websocket_request_target(self.websocket_url)} HTTP/1.1\r\n"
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
            (
                line.split(":", 1)[1].strip()
                for line in headers
                if line.lower().startswith("sec-websocket-accept:")
            ),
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
            "expression": "(() => {"
            "const pageRoot = document.querySelector('#flights') || "
            "document.querySelector('#tracked-cards');"
            "const bounds = pageRoot?.getBoundingClientRect();"
            "return document.readyState === 'complete' && "
            "document.visibilityState === 'visible' && !!bounds && "
            "bounds.width > 0 && bounds.height > 0 && "
            "document.documentElement.clientWidth > 0 && "
            "document.documentElement.clientHeight > 0 && "
            "getComputedStyle(document.body).backgroundColor === 'rgb(6, 9, 14)';"
            "})()",
            "returnByValue": True,
        },
    )
    return evaluation.get("result", {}).get("value") is True
