"""Runs scripts/asterisk/enable_call_safety_net.sh against a stand-in `podman`: apply, refusals and rollback."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ASTERISK = Path(__file__).resolve().parents[2] / "scripts" / "asterisk"
OLD_DIALPLAN = "[business-acme]\nexten => s,1,AudioSocket(${CONCIERGE_CALL},bridge:9510)\n"

# Like the real CLI, `dialplan show` prints far more than a pipe holds, so a reader that leaves early breaks it.
PODMAN = r'''#!/usr/bin/env python3
import os, sys
from pathlib import Path
box = Path(os.environ["BOX"]); args = sys.argv[1:]; line = " ".join(args)
with open(box / "podman.log", "a") as log: log.write(line + "\n")
if args[0] == "compose":
    starts = (box / "podman.log").read_text().count("up -d")
    if starts <= int(os.environ.get("FAILED_STARTS", 0)):
        (box / "down").touch(); sys.exit(125)
    (box / "down").unlink(missing_ok=True)
elif args[0] == "ps": print(os.environ.get("NAMES", "asterisk-pbx-1"))
elif "asterisk" in args and "-rx" in args:
    if (box / "down").exists(): sys.exit(125)
    ask = args[-1]
    if ask == "pjsip show registrations": print(" concierge-reg  Registered  (exp. 3361s)")
    elif ask == "core show channels count": print(os.environ.get("CALLS", "0 active channels\n0 active calls\n0 calls processed"))
    elif ask == "dialplan show":
        print((box / "rel/generated/extensions.conf").read_text()); print("filler line\n" * 60000)
    elif ask == "dialplan reload": print("Dialplan reloaded.")
'''


@pytest.fixture
def box(tmp_path):
    rel, shared, stubs = tmp_path / "rel", tmp_path / "shared", tmp_path / "bin"
    (rel / "generated").mkdir(parents=True)
    (shared / "voicemail").mkdir(parents=True)
    stubs.mkdir()
    shutil.copy(ASTERISK / "render_routes.py", rel)
    shutil.copytree(ASTERISK / "sounds", rel / "sounds")
    shutil.copy(ASTERISK / "routes.example.json", shared / "asterisk-routes.json")
    (shared / "phone.env").write_text("")
    render = ["python3", "render_routes.py", str(shared / "asterisk-routes.json"), str(rel / "generated"), "bridge", "192.0.2.1"]
    subprocess.run(render, cwd=rel, check=True, capture_output=True)
    (rel / "generated/extensions.conf").write_text(OLD_DIALPLAN)
    for name, body in {"podman": PODMAN, "sleep": "#!/bin/sh\n"}.items():
        (stubs / name).write_text(body)
        (stubs / name).chmod(0o755)

    def run(**env):
        return subprocess.run(
            ["bash", str(ASTERISK / "enable_call_safety_net.sh")], capture_output=True, text=True, timeout=120,
            env={**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "BOX": str(tmp_path), "REL": str(rel),
                 "SHARED": str(shared), "BACKUPS": str(tmp_path / "backups"), "PUBLIC_IP": "192.0.2.1", **env})

    run.dialplan = rel / "generated/extensions.conf"
    run.log = tmp_path / "podman.log"
    return run


def test_apply_keeps_the_new_dialplan(box):
    done = box()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Applied." in done.stdout and "rolling back" not in done.stdout
    assert "CALL_FILE" in box.dialplan.read_text()


def test_a_renamed_container_gets_its_name_back(box):
    assert box(NAMES="0a1b2c_asterisk-pbx-1").returncode == 0
    assert "rename 0a1b2c_asterisk-pbx-1 asterisk-pbx-1" in box.log.read_text()


@pytest.mark.parametrize("calls", ["2 active channels\n1 active call\n5 calls processed", "no answer"])
def test_refuses_during_a_call_or_when_it_cannot_tell(box, calls):
    done = box(CALLS=calls)
    assert done.returncode == 2 and "REFUSED" in done.stdout
    assert box.dialplan.read_text() == OLD_DIALPLAN
    assert "up -d" not in box.log.read_text()


def test_a_failed_start_brings_the_line_back_on_the_old_dialplan(box):
    done = box(FAILED_STARTS="1")
    assert done.returncode == 1 and "Rolled back" in done.stdout, done.stdout + done.stderr
    assert box.dialplan.read_text() == OLD_DIALPLAN
    assert box.log.read_text().count("up -d") == 2
