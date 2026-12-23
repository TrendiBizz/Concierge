"""The rendered dialplan inside a real Asterisk (the CI job installs the version production runs).

Source reading is not enough here: Asterisk's AudioSocket ends the dialplan whenever it fails, so the
voicemail lines below it looked right, passed text tests and never ran. Skipped without an asterisk binary.
"""
import importlib.util
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "scripts" / "asterisk"
_spec = importlib.util.spec_from_file_location("render_routes_live", ROOT / "render_routes.py")
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)

pytestmark = pytest.mark.skipif(not shutil.which("asterisk"), reason="needs an asterisk binary")
TRUNK = {"server": "sip.example.invalid", "username": "092431347", "password": "correct-horse-battery"}
RING = {"number": "+64211111111", "seconds": 20}


def wait(check, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        found = check()
        if found:
            return found
        time.sleep(.2)
    return check()


class Pbx:
    def __init__(self, tmp):
        self.tmp, self.spool, self.etc = tmp, tmp / "spool", tmp / "etc"
        self.spool.mkdir()
        shutil.copy(ROOT / "sounds" / "concierge-voicemail-greeting.wav", self.spool)
        shutil.copytree("/etc/asterisk", self.etc)
        # The packaged file says "[directories](!)", a template Asterisk ignores: it would quietly run /etc/asterisk.
        text = "[directories]\n"
        for name in ("astetcdir", "astrundir", "astlogdir", "astspooldir", "astdbdir"):
            target = self.etc if name == "astetcdir" else tmp / name
            target.mkdir(exist_ok=True)
            text += f"{name} => {target}\n"
        (self.etc / "asterisk.conf").write_text(text)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.calls = []
        self.proc = None

    def bridge(self, seconds):
        """A stand-in assistant: takes each call, holds it, then drops the link."""
        def serve():
            while True:
                try:
                    conn, _ = self.server.accept()
                except OSError:
                    return
                self.calls.append(conn.recv(19)[3:].hex())
                time.sleep(seconds)
                conn.close()
        threading.Thread(target=serve, daemon=True).start()

    def start(self, ring=None, owner="", blocked=()):
        row = {"tenant": "acme", "number": "+6495550001", "port": self.port, "blocked_callers": list(blocked)}
        if ring:
            row["ring_owner"] = ring
        text, _ = rr.render([row], "127.0.0.1", None, TRUNK, voicemail_dir=str(self.spool))
        text = text.replace("PJSIP/64211111111@concierge-reg", "Local/s@owner")
        text += ("[owner]\n" + owner + "\n[caller]\nexten => s,1,Set(CALLERID(num)=0215551234)\n"
                 " same => n,Goto(business-acme,s,1)\n")
        (self.etc / "extensions.conf").write_text(text)
        self.log = open(self.tmp / "console.log", "w")
        self.proc = subprocess.Popen(["asterisk", "-C", str(self.etc / "asterisk.conf"), "-f", "-vvv"],
                                     stdout=self.log, stderr=subprocess.STDOUT)
        assert wait(lambda: "fully booted" in self.cli("core waitfullybooted"), 60), self.console()
        # Match the loaded context: "There is no existence of 'business-acme' context" also has the name in it.
        shown = self.cli("dialplan show business-acme")
        assert "[ Context 'business-acme' created by" in shown, (shown, self.console())

    def cli(self, command):
        return subprocess.run(["asterisk", "-C", str(self.etc / "asterisk.conf"), "-rx", command],
                              capture_output=True, text=True).stdout

    def console(self):
        return (self.tmp / "console.log").read_text()[-6000:]

    def call(self):
        said = self.cli("channel originate Local/s@caller application Milliwatt")
        assert "No such command" not in said, (said, self.console())

    def hang_up(self):
        self.cli("channel request hangup all")

    def files(self):
        return sorted(p.suffix[1:] for p in self.spool.glob("acme__*__0215551234.*"))

    def stop(self):
        self.server.close()
        if self.proc:
            self.cli("core stop now")
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


@pytest.fixture
def pbx(tmp_path):
    box = Pbx(tmp_path)
    yield box
    box.stop()


def voicemail(pbx):
    return wait(lambda: any(p.stat().st_size > 30000 for p in pbx.spool.glob("acme__*.wav")), 40)


def test_bridge_down_the_caller_can_leave_a_voicemail(pbx):
    pbx.server.close()
    pbx.start()
    pbx.call()
    assert voicemail(pbx), pbx.console()
    pbx.hang_up()
    assert wait(lambda: pbx.files() == ["ai", "wav"]), (pbx.files(), pbx.console())


def test_the_assistant_dropping_out_mid_call_leads_to_voicemail(pbx):
    pbx.bridge(2)
    pbx.start()
    pbx.call()
    assert voicemail(pbx), pbx.console()
    assert len(pbx.calls) == 1 and pbx.files() == ["ai", "wav"]


def test_a_caller_who_hangs_up_leaves_the_note_and_the_same_id_the_bridge_saw(pbx):
    pbx.bridge(60)
    pbx.start()
    pbx.call()
    assert wait(lambda: pbx.calls), pbx.console()
    pbx.hang_up()
    time.sleep(2)
    assert pbx.files() == ["ai"]
    assert next(pbx.spool.glob("acme__*.ai")).name.split("__")[1].replace("-", "") == pbx.calls[0]


@pytest.mark.parametrize("owner,hangs_up,expected", [
    ("exten => s,1,Ringing()\n same => n,Wait(30)", True, ["missed"]),
    ("exten => s,1,Answer()\n same => n,Wait(30)", True, ["owner"]),
    ("exten => s,1,Hangup(17)", False, ["ai"]),
])
def test_ring_the_owner_first_records_how_it_ended(pbx, owner, hangs_up, expected):
    pbx.bridge(60)
    pbx.start(RING, owner)
    pbx.call()
    assert wait(lambda: pbx.files() == (["ring"] if hangs_up else expected)), (pbx.files(), pbx.console())
    if hangs_up:
        time.sleep(3)
        pbx.hang_up()
    assert wait(lambda: pbx.files() == expected), (pbx.files(), pbx.console())


@pytest.mark.parametrize("ring", [None, RING])
def test_a_blocked_caller_is_noted_and_never_answered(pbx, ring):
    pbx.bridge(60)
    pbx.start(ring, blocked=["0215551234"])
    pbx.call()
    assert wait(lambda: pbx.files() == ["blocked"]), (pbx.files(), pbx.console())
    assert not pbx.calls
