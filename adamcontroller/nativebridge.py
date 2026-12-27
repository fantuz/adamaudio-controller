"""Private, offline JSON-lines bridge for the native macOS preview.

The bridge deliberately exposes only in-memory Demo state.  It never imports
the discovery, transport, audio or file workflow modules.  Live monitor
control belongs to the existing guarded engine and needs a later, separately
qualified adapter.
"""

from __future__ import annotations

import json
import sys
from collections import deque
from dataclasses import asdict, dataclass
from typing import BinaryIO

from . import __version__
from .models import A_SERIES, PROFILES
from .readiness import self_test

FORMAT = "adamaudio-controller/native-bridge"
PROTOCOL = 1
MAX_FRAME = 64 * 1024
MAX_REQUEST_ID = 64
GAIN_MIN_DB = -60.0
GAIN_MAX_DB = 12.0
_MUTATIONS = {
    "enable_demo",
    "disable_demo",
    "set_profile",
    "step_gain",
    "set_mute",
    "set_dim",
    "reset",
}


@dataclass
class DemoState:
    revision: int = 0
    demo_enabled: bool = False
    profile: str | None = None
    gain_db: float = 0.0
    muted: bool = False
    dimmed: bool = False


class NativeBridge:
    """Handle one native UI session without persistence or external I/O."""

    def __init__(self):
        self.state = DemoState()
        self._recent_ids: deque[str] = deque(maxlen=128)
        self._recent_id_set: set[str] = set()

    @staticmethod
    def _profiles():
        return [
            {
                "model": profile.model,
                "family": profile.family,
                "controls": profile.family == A_SERIES,
            }
            for profile in PROFILES
        ]

    def _state(self):
        state = asdict(self.state)
        selected = next((p for p in self._profiles() if p["model"] == state["profile"]), None)
        state.update(
            profiles=self._profiles(),
            controls_enabled=bool(state["demo_enabled"] and selected and selected["controls"]),
        )
        return state

    def _response(self, request_id, *, ok=True, error=None, report=None):
        result = {
            "format": FORMAT,
            "protocol": PROTOCOL,
            "id": request_id,
            "ok": ok,
            "version": __version__,
            "capabilities": ["offline-readiness", "demo-controls"],
            "state": self._state(),
        }
        if error is not None:
            result["error"] = error
        if report is not None:
            result["report"] = report
        return result

    def _error(self, request_id, code, message):
        return self._response(request_id, ok=False, error={"code": code, "message": message})

    def _remember(self, request_id):
        if len(self._recent_ids) == self._recent_ids.maxlen:
            self._recent_id_set.discard(self._recent_ids[0])
        self._recent_ids.append(request_id)
        self._recent_id_set.add(request_id)

    def handle(self, request):
        if not isinstance(request, dict):
            return self._error(None, "invalid_request", "Request must be a JSON object.")
        request_id = request.get("id")
        if not isinstance(request_id, str) or not request_id or len(request_id) > MAX_REQUEST_ID:
            return self._error(None, "invalid_id", "Use a non-empty request ID up to 64 characters.")
        if request_id in self._recent_id_set:
            return self._error(request_id, "duplicate_id", "Request ID was already used.")
        self._remember(request_id)
        if request.get("protocol") != PROTOCOL:
            return self._error(request_id, "incompatible_protocol", "Protocol 1 is required.")
        method = request.get("method")
        if not isinstance(method, str):
            return self._error(request_id, "invalid_method", "Method must be a string.")
        if method == "hello" or method == "state":
            return self._response(request_id)
        if method == "self_test":
            return self._response(request_id, report=self_test())
        if method not in _MUTATIONS:
            return self._error(request_id, "unknown_method", "Method is not available.")
        if request.get("expected_revision") != self.state.revision:
            return self._error(
                request_id,
                "stale_revision",
                "State changed. Read it again before retrying.",
            )
        error = self._mutate(method, request.get("params", {}))
        if error is not None:
            return self._error(request_id, *error)
        self.state.revision += 1
        return self._response(request_id)

    def _mutate(self, method, params):
        if not isinstance(params, dict):
            return "invalid_params", "Parameters must be a JSON object."
        if method == "enable_demo":
            profile = params.get("profile", "A7V")
            if not self._known_profile(profile):
                return "invalid_profile", "Choose a listed Demo profile."
            self.state = DemoState(revision=self.state.revision, demo_enabled=True, profile=profile)
            return None
        if method == "disable_demo":
            self.state = DemoState(revision=self.state.revision)
            return None
        if method == "set_profile":
            if not self.state.demo_enabled:
                return "demo_disabled", "Enable Demo before choosing a profile."
            profile = params.get("profile")
            if not self._known_profile(profile):
                return "invalid_profile", "Choose a listed Demo profile."
            self.state.profile = profile
            self.state.gain_db = 0.0
            self.state.muted = False
            self.state.dimmed = False
            return None
        if not self._controls_enabled():
            return "controls_unavailable", "This Demo profile is read-only."
        if method == "step_gain":
            delta = params.get("delta_db")
            if not isinstance(delta, (int, float)) or isinstance(delta, bool) or abs(delta) != 0.5:
                return "invalid_step", "Gain steps must be exactly -0.5 or +0.5 dB."
            self.state.gain_db = min(
                GAIN_MAX_DB,
                max(GAIN_MIN_DB, round((self.state.gain_db + float(delta)) * 2) / 2),
            )
        elif method in ("set_mute", "set_dim"):
            value = params.get("value")
            if not isinstance(value, bool):
                return "invalid_value", "The control value must be true or false."
            setattr(self.state, "muted" if method == "set_mute" else "dimmed", value)
        elif method == "reset":
            self.state.gain_db = 0.0
            self.state.muted = False
            self.state.dimmed = False
        return None

    @staticmethod
    def _known_profile(model):
        return isinstance(model, str) and any(profile.model == model for profile in PROFILES)

    def _controls_enabled(self):
        return self.state.demo_enabled and any(
            profile.model == self.state.profile and profile.family == A_SERIES
            for profile in PROFILES
        )


def _write(stream: BinaryIO, response):
    data = json.dumps(response, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
    stream.write(data)
    stream.flush()


def serve(input_stream: BinaryIO | None = None, output_stream: BinaryIO | None = None):
    """Serve bounded requests until EOF; stdout is reserved for protocol JSON."""
    source = input_stream or sys.stdin.buffer
    target = output_stream or sys.stdout.buffer
    bridge = NativeBridge()
    while True:
        line = source.readline(MAX_FRAME + 1)
        if not line:
            return 0
        if len(line) > MAX_FRAME:
            while line and not line.endswith(b"\n"):
                line = source.readline(MAX_FRAME + 1)
            _write(
                target,
                bridge._error(None, "frame_too_large", "Request exceeds 64 KiB."),
            )
            continue
        try:
            request = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            _write(target, bridge._error(None, "invalid_json", "Request is not valid JSON."))
            continue
        _write(target, bridge.handle(request))

