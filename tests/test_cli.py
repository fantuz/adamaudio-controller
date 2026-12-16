"""All CLI commands run against local synthetic data with sockets disabled."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from adamcontroller.cli import main
from adamcontroller.explorer import Snapshot, inspect_monitor
from adamcontroller.sample import Sample, _text
from adamcontroller.session import VirtualSpeaker


class Monitor(Sample):
    ip = "192.0.2.33"
    port = 12345
    closed = False

    def __init__(self):
        super().__init__(VirtualSpeaker("PRIVATE", -8))

    def _call(self, ono, level, index, arg=b""):
        if (ono, level, index) == (1, 3, 6):
            return 1, _text("ADAM Audio") + _text("A7V") + _text("Example")
        return super()._call(ono, level, index, arg)

    def close(self):
        self.closed = True


class CliTests(unittest.TestCase):
    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with (
            patch("socket.socket", side_effect=AssertionError("No network access")),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = main(args)
        self.assertEqual(code, expected, err.getvalue())
        if code == 2:
            self.assertTrue(err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            self.assertEqual(out.getvalue(), "")
        else:
            self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_discovery(self):
        with patch("adamcontroller.cli.discover") as find:
            for invalid in ("0", "nan", "inf", "61"):
                self.invoke("discover", "--seconds", invalid, expected=2)
            find.assert_not_called()
            find.return_value = [("Private name", Monitor.ip, Monitor.port)]
            result = json.loads(self.invoke("discover", "--json", "--seconds", "1.5"))
            self.assertEqual(result, [{"ip": Monitor.ip, "port": Monitor.port}])
            find.assert_called_once_with(1.5, include_tcp=True)
            self.assertIn("192.0.2.33:12345", self.invoke("discover"))
            find.return_value = []
            self.assertEqual(json.loads(self.invoke("discover", "--json", expected=1)), [])

    def test_models_offline_and_preview_inspect(self):
        models = json.loads(self.invoke("models", "--json"))
        self.assertEqual(len(models), 7)
        self.assertIn("Sub8 PRO", self.invoke("models"))

        class Sub(Monitor):
            transport = "tcp"

            def _call(self, ono, level, index, arg=b""):
                if (ono, level, index) == (1, 3, 6):
                    return 1, _text("ADAM Audio") + _text("Sub10 PRO") + _text("Example")
                return super()._call(ono, level, index, arg)

        address = "tcp://" + Monitor.ip + ":45100"
        with patch(
            "adamcontroller.cli.discover", return_value=[("Sub", "tcp://" + Monitor.ip, 45100)]
        ):
            self.assertIn(address, self.invoke("discover"))
            self.assertEqual(json.loads(self.invoke("discover", "--json"))[0]["transport"], "tcp")
        with patch("adamcontroller.cli.TcpReader", return_value=Sub()) as client:
            text = self.invoke("inspect", address)
            client.assert_called_once_with(Monitor.ip, 45100)
            self.assertIn("Read-only AES70 preview", text)
            self.assertIn("Global Settings", text)
            self.assertNotIn("PRIVATE", text)
            report = json.loads(self.invoke("inspect", address, "--json"))
            self.assertNotIn("Ext trim", report["fields"])
            self.assertEqual(report["transport"], "tcp")
            self.assertEqual(report["firmware_check"]["comparison"], "unknown")

    def test_read_only(self):
        with patch("adamcontroller.cli.Speaker") as factory:
            self.invoke("inspect", "224.0.0.1", expected=2)
            self.invoke("inspect", "192.0.2.33:65536", expected=2)
            self.invoke("inspect", "192.0.2.33", "--identify", expected=2)
            self.invoke("mute", expected=2)
            factory.assert_not_called()

    def test_inspect_and_close(self):
        monitor = Monitor()
        with patch("adamcontroller.cli.Speaker", return_value=monitor) as factory:
            public = self.invoke("inspect", "192.0.2.33:12345", "--json")
            factory.assert_called_once_with(Monitor.ip, Monitor.port)
            self.assertTrue(monitor.closed)
            self.assertTrue(json.loads(public)["redacted"])
            self.assertEqual(json.loads(public)["fields"]["Ext trim"], "-4.0 dB")
            summary = self.invoke("inspect", Monitor.ip)
            factory.assert_called_with(Monitor.ip, 49494)
            self.assertIn("-4.0 dB", summary)
            for token in ("PRIVATE", Monitor.ip, "Demo E", "response_hex", "Example input meter"):
                self.assertNotIn(token, public + summary)

    def test_unreachable_and_io_failure(self):
        with (
            patch("adamcontroller.cli.Speaker") as factory,
            patch("adamcontroller.cli.inspect_monitor") as read,
        ):
            read.return_value = Snapshot(Monitor.ip, notices=["No reply"])
            out = self.invoke("inspect", Monitor.ip, "--json", expected=1)
            self.assertEqual(json.loads(out)["notices"], ["No reply"])
            factory.return_value.close.assert_called_once()
            read.side_effect = OSError("Unavailable")
            self.invoke("inspect", Monitor.ip, expected=2)
            self.assertEqual(factory.return_value.close.call_count, 2)

    def test_inspect_firmware_text_json_and_undecoded_reply(self):
        class Device(Monitor):
            malformed = False

            def _call(self, ono, level, index, arg=b""):
                if (ono, level, index) == (1, 3, 6):
                    return 1, _text("ADAM Audio") + _text("A7V") + _text("Example")
                if self.malformed and ono == 0x03050023:
                    return 4, b""
                return super()._call(ono, level, index, arg)

        device = Device()
        with patch("adamcontroller.cli.Speaker", return_value=device):
            text = self.invoke("inspect", Monitor.ip)
            self.assertIn("2025-06-18 09:30:00", text)
            self.assertIn("0x15A49780", text)
            fields = json.loads(self.invoke("inspect", Monitor.ip, "--json"))["fields"]
            self.assertEqual(fields["Application firmware"], "2025-06-18 09:30:00")
            self.assertEqual(fields["Firmware ID"], "0x15A49780")
            device.malformed = True
            self.assertRegex(
                self.invoke("inspect", Monitor.ip), r"Application firmware\s+Undecoded"
            )

    def test_offline_diff(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.json", Path(folder) / "b.json"
            report = inspect_monitor(Monitor())
            a.write_text(json.dumps(report.export(True)), encoding="utf8")
            original = json.loads(self.invoke("diff", str(a), str(a), "--json"))
            self.assertEqual(original, {"same_monitor": True, "changes": []})
            report.fields["Ext trim"] = "-4.5 dB"
            b.write_text(json.dumps(report.export()), encoding="utf8")
            summary = self.invoke("diff", str(a), str(b))
            self.assertIn("-4.0 dB -> -4.5 dB", summary)
            text = self.invoke("diff", str(a), str(b), "--json")
            self.assertIsNone(json.loads(text)["same_monitor"])
            self.assertIn("Ext trim", [row["field"] for row in json.loads(text)["changes"]])
            for token in ("PRIVATE", Monitor.ip, "Demo E", "response_hex", "Example input meter"):
                self.assertNotIn(token, text + summary)
            b.write_text("{}", encoding="utf8")
            self.invoke("diff", str(a), str(b), expected=2)
