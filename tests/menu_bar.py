"""Tests the menu bar app without clicking on screen and without paper. Needs the installed driver.

Clicks items through the app's --click option. Leaves out the ones that change this Mac: "Print from
phone" (tests/phone_printing.py covers what is behind it), "Open at login" and "Quit".
"""
import os
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from decode import decode                                # noqa: E402
from print_system import PPD, listen                     # noqa: E402

QUEUE = "M2026_menutest"        # its own, so that it can run next to the other tests
APP = os.path.join(os.path.dirname(HERE), "build", "Samsung M2026.app")


def click(title, queue=QUEUE):
    return subprocess.run([os.path.join(APP, "Contents", "MacOS", "Samsung M2026"), "--click", title], check=True,
                          capture_output=True, text=True, timeout=60, env={**os.environ, "M2026_QUEUE": queue}).stdout


def main():
    failed = 0

    def check(name, good, detail=""):
        nonlocal failed
        failed += not good
        print(("ok    " if good else "FAIL  ") + name + ("" if good else f": {detail}"))

    subprocess.run(["codesign", "--verify", "--strict", APP], check=True)
    awake = "Keep Mac awake while plugged in"
    before, once, twice = click(""), click(awake), click(awake)
    check("keep awake switches and is remembered", (f"[x] {awake}" in before) != (f"[x] {awake}" in once)
          and (f"[x] {awake}" in before) == (f"[x] {awake}" in twice), before + once + twice)

    server, jobs = socket.create_server(("127.0.0.1", 0)), []
    threading.Thread(target=listen, args=(server, jobs, threading.Event()), daemon=True).start()
    subprocess.run(["lpadmin", "-p", QUEUE, "-E", "-v", f"socket://127.0.0.1:{server.getsockname()[1]}", "-P", PPD,
                    "-o", "printer-is-shared=false", "-o", "printer-error-policy=abort-job"],
                   check=True, capture_output=True)
    try:
        said = click("Print test page")
        deadline = time.time() + 20
        while not jobs and time.time() < deadline:
            time.sleep(.1)
        pages = decode(jobs[0])[1] if jobs else []
        check("test page: one A4 sheet", [p.name for p in pages] == ["A4"] and "PROBLEM" not in said, said)
    finally:
        subprocess.run(["cancel", "-a", "-x", QUEUE], capture_output=True)
        subprocess.run(["lpadmin", "-x", QUEUE], check=True, capture_output=True)
        server.close()
    said = click("Print test page", queue="M2026_no_such_printer")
    check("a missing printer is reported", "PROBLEM: The test page could not be printed" in said, said)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
