"""Optional isolated Edge layout check. Run python -m tests.check_remote_browser in Sandbox."""

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import closing
from html import unescape
from pathlib import Path
from unittest.mock import patch

from adamcontroller.remotepage import PAGE

# Resize one real document, preserving focus, button state and the connection across rotations.
# The fixture never opens a socket. Fragment parsing is separately covered by remote_browser.mjs.
HARNESS = r"""<!doctype html><meta charset="utf-8"><pre id="result">pending</pre>
<iframe width="320" height="568" style="border:0"></iframe>
<script>
const result = document.querySelector('#result'), frame = document.querySelector('iframe');
const sizes = [[320,568],[375,812],[390,844],[568,320],[667,375],[844,390],[768,1024],[1024,768],
               [1280,800],[1024,640],[853,533],[640,400]];
let at = 'startup';
function check(value, message) {
  if (!value) throw new Error(at + ' ' + message);
}
frame.onload = async () => {
  try {
    const w = frame.contentWindow, d = frame.contentDocument;
    const node = id => d.getElementById(id);
    const actions = ['down', 'up', 'mute', 'dim'];
    const status = {
      mode:'demo', permission:'pending', age_ms:80, seq:0, revision:1, result:'idle',
      connected:true, ready:true, busy:false, model:'A8H', target:'Desktop pair', pair_count:1,
      left_db:-19.5, right_db:-20, limit_db:0, muted:false, dimmed:false,
      can_up:true, can_down:true, can_mute:true, can_dim:true
    };
    const response = (data, code=200) => ({ok:true, status:code, json:async () => ({...data})});
    w.fetch = async (path, request) => {
      if (path === '/pair') return response({token:'c'.repeat(48),id:12});
      if (path === '/status') return response(status);
      if (path === '/leave') return response({});
      check(path === '/command', 'unknown request');
      const {seq,action,value,revision} = JSON.parse(request.body);
      check(revision === status.revision, 'wrong displayed revision');
      status.revision++;
      status.seq = seq;
      status.result = 'confirmed';
      if (action === 'step') {
        status.left_db += value/2;
        status.right_db += value/2;
      }
      if (action === 'mute') status.muted = value;
      if (action === 'dim') status.dimmed = value;
      return response({seq},202);
    };
    const rect = id => node(id).getBoundingClientRect();
    function layout(stage, ids, buttons) {
      for (const [width,height] of sizes) {
        at = stage + ' ' + width + 'x' + height;
        frame.width = width;
        frame.height = height;
        frame.getBoundingClientRect();
        w.scrollTo(0,0);
        const viewport = d.documentElement;
        check(w.innerWidth === width && w.innerHeight === height, 'viewport mismatch');
        check(viewport.scrollWidth <= viewport.clientWidth + 1, 'horizontal page overflow');
        for (const id of ids) {
          const box = rect(id);
          check(box.width && box.height && box.left >= 0 && box.right <= viewport.clientWidth+1,
                id + ' off page');
          check(node(id).scrollWidth <= node(id).clientWidth+1, id + ' clipped');
        }
        for (const id of buttons) {
          const box = rect(id);
          check(box.width >= 44 && box.height >= 44, id + ' touch target below 44px');
          check(box.bottom <= height+1, id + ' needs scroll (' + Math.round(box.bottom) + 'px)');
          const hit = d.elementFromPoint(box.x + box.width/2, box.y + box.height/2);
          check(node(id).contains(hit), id + ' obstructed');
        }
        if (stage === 'control') {
          check(rect('session').bottom <= rect('board').top &&
                rect('board').bottom <= rect('notice').top, 'status overlaps controls');
          check(rect('readings').bottom <= rect('controls').top ||
                rect('readings').right <= rect('controls').left, 'panel overlap');
          check(rect('down').right <= rect('trim').left && rect('trim').right <= rect('up').left,
                'trim overlap');
          check(d.activeElement === node('up'), 'focus lost while resizing');
        }
      }
    }
    layout('invite', ['intro','pair'], ['pair']);
    await node('pair').onclick();
    check(node('board').hidden && node('client').textContent === 'Browser 12','approval missing');
    layout('approval', ['session','client','access','notice'], ['leave']);
    status.permission = 'control';
    // Trigger a fresh poll the same way a returning foreground tab would.
    d.dispatchEvent(new w.Event('visibilitychange'));
    await new Promise(resolve => setTimeout(resolve, 20));
    check(!node('board').hidden,'no readings');
    node('stats').open = true;
    node('up').focus();
    layout('control', ['session','access','notice','readings','left','right','controls','trim',
                       'limit','stats','latency','jitter','age','missed',...actions], ['leave',...actions]);
    for (const id of ['up','down','mute','dim']) {
      at = id;
      const button = node(id);
      button.focus();
      check(button.getAttribute('aria-disabled') === 'false', 'unavailable');
      await button.onclick();
      check(node('notice').textContent.startsWith('Confirmed'), 'no readback');
      check(d.activeElement === button,'focus lost on readback');
      if (id === 'up') check(node('trim').textContent === '−19.0', 'step failed');
      if (id === 'down') check(node('trim').textContent === '−19.5', 'step failed');
      if (id === 'mute' || id === 'dim') check(button.getAttribute('aria-pressed') === 'true','toggle failed');
    }
    await node('leave').onclick();
    check(node('board').hidden && !node('intro').hidden, 'leave failed');
    result.textContent = 'PASS ' + sizes.length + ' viewport sizes x 3 states, focus and 4 controls';
  } catch (error) {
    result.textContent = 'FAIL ' + error.message;
  } finally {
    frame.remove();
  }
};
frame.srcdoc = REMOTE_PAGE;
</script>"""


DRIVER = """
(async () => {
  const output = document.createElement('pre');
  output.id = 'result';
  output.textContent = 'pending';
  document.body.appendChild(output);
  const el = id => document.getElementById(id);
  try {
    if (!el('pair').onclick) throw new Error('script or invite missing');
    await el('pair').onclick();
    if (el('access').textContent !== 'Control') throw new Error('no approval');
    if (getComputedStyle(el('board')).display !== 'grid') throw new Error('stylesheet missing');
    await el('mute').onclick();
    if (el('mute').getAttribute('aria-pressed') !== 'true' ||
        !el('notice').textContent.startsWith('Confirmed')) throw new Error('no readback');
    await el('leave').onclick();
    output.textContent = 'PASS pairing, origin, access, mute, readback and leave';
  } catch (error) {
    output.textContent = 'FAIL ' + error.message;
  }
})();
"""


def check_loopback(browser: str) -> None:
    """Let the real browser talk to a disposable Demo server with a simulated desktop."""
    from adamcontroller import remote

    sample = dict(
        mode="demo",
        connected=True,
        model="A7V",
        target="Desktop pair",
        pair_count=1,
        left_db=-10.0,
        right_db=-10.0,
        limit_db=0.0,
        muted=False,
        dimmed=False,
        can_up=True,
        can_down=True,
        can_mute=True,
        can_dim=True,
    )

    class Demo(remote.Remote):
        def request(self, path, data, token=""):
            status, reply = super().request(path, data, token)
            if path == "/pair" and status == 200:
                self.permit(reply["id"], "control")
                self.publish(sample, True)
            if path == "/command" and status == 202:
                ok = self.take() == ("mute", True)
                self.publish(dict(sample, muted=ok), True)
                self.finish(ok)
            return status, reply

    # Keep both shipped CSP hashes intact. Allow just one extra hashed test driver.
    digest = base64.b64encode(hashlib.sha256(DRIVER.encode()).digest()).decode("ascii")
    headers = remote._PROTECTION.replace("script-src ", f"script-src 'sha256-{digest}' ")
    page = PAGE.replace("</body>", f"<script>{DRIVER}</script></body>")
    broker = Demo()
    with (
        patch.object(remote, "PAGE", page),
        patch.object(remote, "_PROTECTION", headers),
        closing(remote.RemoteServer(broker).start()) as server,
    ):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            run_browser(browser, Path(tmp), server.url + "/#" + broker.invite(), "loopback")
        counts = broker.report()["counts"]
        if not all(counts.get(key) == 1 for key in ("paired", "mute", "confirmed", "left")):
            raise SystemExit("Unexpected server receipt counts")


def find_browser() -> str:
    for folder in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if folder in os.environ:
            path = Path(os.environ[folder]) / "Microsoft/Edge/Application/msedge.exe"
            if path.is_file():
                return str(path)
    return shutil.which("msedge") or shutil.which("chromium") or ""


def run_browser(browser: str, tmp: Path, url: str, name: str) -> None:
    try:
        run = subprocess.run(
            [
                browser,
                "--headless=new",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--disable-extensions",
                "--disable-gpu",
                "--window-size=1450,1200",
                f"--user-data-dir={tmp / 'profile'}",
                "--virtual-time-budget=3000",
                "--dump-dom",
                url,
            ],
            capture_output=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise SystemExit(f"Remote {name} timed out") from None
    result = re.search(r'<pre id="result">([^<]+)</pre>', run.stdout.decode(errors="replace"))
    message = unescape(result[1]) if result else "no rendered result"
    if run.returncode or not message.startswith("PASS "):
        raise SystemExit(f"Remote {name} failed (exit {run.returncode}). {message}")
    print(f"Remote {name} {message}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", default=find_browser(), help="Path to Edge or Chromium")
    parser.add_argument("--loopback", action="store_true", help="Also exercise a Demo HTTP server")
    args = parser.parse_args()
    if not args.browser:
        parser.error("Browser unavailable. Specify --browser PATH")
    # An about:srcdoc document has no fragment of its own.
    page = PAGE.replace("location.hash.slice(1)", "'a'.repeat(48)")
    fixture = HARNESS.replace("REMOTE_PAGE", json.dumps(page).replace("<", r"\u003c"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / "test.html"
        path.write_text(fixture, encoding="utf-8")
        run_browser(args.browser, Path(tmp), path.as_uri(), "layout")
    if args.loopback:
        check_loopback(args.browser)


if __name__ == "__main__":
    main()
