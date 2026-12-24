"""Tests the menu bar app without clicking on screen and without paper. Needs the installed driver.

Clicks items through the app's --click option. Leaves out the ones that change this Mac: "Print from
phone" (tests/phone_printing.py covers what is behind it), "Open at login" and "Quit".
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from decode import decode                                # noqa: E402
from print_system import PPD, listen                     # noqa: E402

QUEUE = "M2026_menutest"        # its own, so that it can run next to the other tests
APP = os.path.join(os.path.dirname(HERE), "build", "Samsung M2026.app")
PROGRAM = os.path.join(APP, "Contents", "MacOS", "Samsung M2026")


def click(title, queue=QUEUE, **settings):
    return subprocess.run([PROGRAM, "--click", title], check=True,
                          capture_output=True, text=True, timeout=60, env={**os.environ, "M2026_QUEUE": queue, **settings}).stdout


def main():
    failed = 0

    def check(name, good, detail=""):
        nonlocal failed
        failed += not good
        print(("ok    " if good else "FAIL  ") + name + ("" if good else f": {detail}"))

    subprocess.run(["codesign", "--verify", "--strict", APP], check=True)
    for name, reply, shows in (
            ("asleep (a real reply)", "010103ff21000000", "33%"),
            ("ready", "010101ff64000000", "100%"),
            ("running low", "020554f00a000000", "10%, running low"),
            ("worn out", "040544f000000000", "0%, replace it now"),
            ("cover open", "0408030021000000", "not known"),
            ("no cartridge", "040507f421000000", "not known"),
            ("no percentage given", "010103ffff000000", "not known"),
            ("question not supported", b"NOTSPPRT".hex(), "not known"),
            ("cut short", "010103ff21", "not known")):
        said = subprocess.run([PROGRAM, "--toner", reply], capture_output=True, text=True, timeout=20).stdout.strip()
        check(f"toner, {name}: {shows}", said == shows, said)

    awake = "Keep Mac awake while plugged in"
    before, once, twice = click(""), click(awake), click(awake)
    check("keep awake switches and is remembered", (f"[x] {awake}" in before) != (f"[x] {awake}" in once)
          and (f"[x] {awake}" in before) == (f"[x] {awake}" in twice), before + once + twice)

    # Phone printing, with a stand-in for phone-printing.sh that only keeps what it is told
    with tempfile.TemporaryDirectory() as work:
        script, state = os.path.join(work, "script"), os.path.join(work, "state")
        with open(script, "w") as f:
            f.write(f'''#!/bin/bash
case "$1" in
  status) cat "{state}" ;;
  on)     echo "On, but paused: this Mac is not on your home network." > "{state}" ;;
  home)   echo 'On: phones see "it".' > "{state}" ;;
  off)    echo "Off." > "{state}" ;;
esac''')
        os.chmod(script, 0o755)
        with open(state, "w") as f:
            f.write("Off.")
        paused, home = "Print from phone: paused, not at home", "This is my home network…"
        for name, title, shown, hidden in (
                ("off", "", "[ ] Print from phone ", home),
                ("turned on away from home", "Print from phone", f"[x] {paused}", None),
                ("away: offers to make this home", "", f"[ ] {home}", None),
                ("this network made home", home, "[x] Print from phone ", home),
                ("turned off", "Print from phone", "[ ] Print from phone ", home)):
            said = click(title, M2026_SCRIPT=script)
            check(f"phone printing, {name}", shown in said and (not hidden or hidden not in said), said)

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
