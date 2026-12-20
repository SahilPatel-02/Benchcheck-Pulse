#!/usr/bin/env python3
"""Checks the kiosk browser's policy with the real Chromium and the real policy file.

The kiosk's Chromium blocks every address except an allow-list (live/config/.../bootpulse.json).
This script opens two pages in headless Chromium and checks that
  * the dashboard (http://127.0.0.1:8080/) opens, and
  * another local address (http://127.0.0.1:9000/) is blocked, and
  * a new tab (what Ctrl+T opens) shows the dashboard, not a "blocked" error.
Run inside Debian, with the policy copied to /etc/chromium/policies/managed/ and the
backend running on port 8080 and a web server on port 9000 whose page says "other site" (see .github/workflows/build.yml).
"""
import json
import subprocess
import sys
import tempfile
import time
import urllib.request

from websockets.sync.client import connect

PORT = 9333


def cdp_page_html(url):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
    target = json.load(urllib.request.urlopen(req, timeout=10))
    with connect(target["webSocketDebuggerUrl"], max_size=None) as ws:
        n = 0

        def call(method, **params):
            nonlocal n
            n += 1
            ws.send(json.dumps({"id": n, "method": method, "params": params}))
            while True:
                msg = json.loads(ws.recv(timeout=30))
                if msg.get("id") == n:
                    return msg

        call("Page.enable")
        call("Page.navigate", url=url)
        time.sleep(6)
        r = call("Runtime.evaluate", expression="document.documentElement.outerHTML", returnByValue=True)
        return r["result"]["result"].get("value", "")


def main():
    chromium = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    prof = tempfile.mkdtemp()
    proc = subprocess.Popen(
        [chromium, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
         f"--remote-debugging-port={PORT}", "--remote-allow-origins=*", f"--user-data-dir={prof}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
                break
            except OSError:
                time.sleep(1)
        else:
            print("FAIL: Chromium did not start")
            return 1
        ok = True
        dash = cdp_page_html("http://127.0.0.1:8080/")
        print("dashboard page:", dash[:200].replace("\n", " "))
        if 'id="tiles"' not in dash:
            print("FAIL: the dashboard did not open (blocked by the browser policy?)")
            ok = False
        other = cdp_page_html("http://127.0.0.1:9000/")
        print("other page:", other[:200].replace("\n", " "))
        if "other site" in other:
            print("FAIL: an address outside the allow-list opened (is the policy being read at all?)")
            ok = False
        # A stray Ctrl+T opens a new tab. It must show the dashboard, not a "page is blocked" error.
        newtab = cdp_page_html("chrome://newtab/")
        print("new tab page:", newtab[:200].replace("\n", " "))
        if 'id="tiles"' not in newtab:
            print("FAIL: a new tab did not show the dashboard (it would show 'This page is blocked')")
            ok = False
        print("PASS" if ok else "FAILED")
        return 0 if ok else 1
    finally:
        proc.terminate()


if __name__ == "__main__":
    sys.exit(main())
