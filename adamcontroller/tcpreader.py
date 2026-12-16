"""Short-lived, getter-only OCP.1 streams for Explorer and CLI inspection."""

import socket
from math import isfinite
from time import monotonic

from .protocol import (
    _HEADER,
    _REQUEST,
    _UINT16,
    ProtocolError,
    StatusError,
    _packet,
    _response,
    endpoint,
)


def inspection_endpoint(text):
    """Keep TCP opt-in and require the advertised port. Never guess the transport."""
    address = text.strip()
    if address.startswith("tcp://"):
        address = address.removeprefix("tcp://")
        port = address.partition(":")[2]
        if not port.isascii() or not port.isdigit():
            raise ValueError("Enter tcp://IPv4:port using the advertised TCP port.")
        return "tcp", *endpoint(address)
    return "udp", *endpoint(address)


class TcpReader:
    """No setter, vendor selector, registration, retries or fallback to UDP."""

    transport = "tcp"

    def __init__(self, ip, port, timeout=1.25):
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("Expected a positive timeout")
        self.ip, self.port = endpoint(f"{ip}:{port}")
        self._timeout = timeout
        self._handle = 0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._sock.settimeout(timeout)
            self._sock.connect((self.ip, self.port))
            self._sock.sendall(_packet(4, _UINT16.pack(30)))
        except Exception:
            self.close()
            raise

    def close(self):
        self._sock.close()

    def _receive(self, size, deadline):
        data = bytearray()
        while len(data) < size:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("TCP reply deadline reached")
            self._sock.settimeout(remaining)
            chunk = self._sock.recv(size - len(data))
            if not chunk:
                raise ProtocolError("Device closed the OCA stream")
            data.extend(chunk)
        return bytes(data)

    def _call(self, obj, level, method):
        self._handle += 1
        body = _REQUEST.pack(_REQUEST.size, self._handle, obj, level, method, 0)
        deadline = monotonic() + self._timeout
        try:
            self._sock.settimeout(self._timeout)
            self._sock.sendall(_packet(1, body))
            while True:
                header = self._receive(_HEADER.size, deadline)
                sync, version, length, _, _ = _HEADER.unpack(header)
                if (sync, version) != (0x3B, 1) or not _HEADER.size <= length + 1 <= 65535:
                    raise ProtocolError("Invalid OCA stream header or frame size")
                data = self._receive(length + 1 - _HEADER.size, deadline)
                result = _response(header + data, self._handle)
                if result is not None:
                    return result
        except StatusError:
            raise  # A complete error reply leaves the next frame aligned.
        except OSError:
            # A partial frame cannot safely be resumed as another reply.
            self.close()
            raise
