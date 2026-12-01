import errno
import socket
import sys
import urllib.error
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import OnAir as module  # noqa: E402

UNREACHABLE = urllib.error.URLError(OSError(errno.EHOSTUNREACH, "No route to host"))


class FakeHomey:
    """Scripted homey_set: each call pops an error (or None for success)."""

    def __init__(self) -> None:
        self.results: deque[Exception | None] = deque()
        self.calls: list[bool] = []

    def __call__(self, on: bool) -> None:
        self.calls.append(on)
        result = self.results.popleft() if self.results else None
        if result is not None:
            raise result


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.chdir(Path(module.__file__).parent)  # parse_args copies .onair.ini from here
    monkeypatch.setattr(module, "HOMECONFIG", str(tmp_path / ".onair.ini"))
    monkeypatch.setattr(sys, "argv", ["OnAir.py", "--address", "homey.local", "--token", "t", "--device", "d"])
    monkeypatch.setattr(module, "local_network_blocked", lambda: False)
    # Run everything synchronously on the test thread.
    monkeypatch.setattr(module.OnAir, "_ui", staticmethod(lambda apply: apply()))
    monkeypatch.setattr(module.OnAir, "background", lambda self, work, done: done(work()))
    onair = module.OnAir()
    onair.homey_set = FakeHomey()
    onair.help_shown = 0

    def show_help(_=None):
        onair.help_shown += 1

    onair.show_local_network_help = show_help
    return onair


def state(app):
    return app.air_on, app.light_on, app.icon_state(), app.menuToggle.title


def test_camera_on_and_off(app):
    app.camera_changed(True)
    assert state(app) == (True, True, "blink", "Turn off")
    app.camera_changed(False)
    assert state(app) == (False, False, "idle", "Turn on")
    assert app.homey_set.calls == [True, False]


def test_camera_on_with_homey_failing_offers_retry(app):
    app.homey_set.results.append(OSError("timed out"))
    app.camera_changed(True)
    assert state(app) == (True, False, "steady", "Retry turning on light")
    assert app.menuStatus.title.startswith("Homey: could not turn light on")
    app.toggle()
    assert state(app) == (True, True, "blink", "Turn off")


def test_failed_manual_on_shows_nothing_on_air(app):
    app.homey_set.results.append(OSError("timed out"))
    app.toggle()
    assert state(app) == (False, False, "idle", "Turn on")


def test_manual_off_while_camera_on(app):
    app.camera_changed(True)
    app.toggle()
    assert state(app) == (False, False, "idle", "Turn on")
    app.camera_changed(False)  # nothing left to switch off
    assert app.homey_set.calls == [True, False]


def test_failed_off_keeps_turn_off(app):
    app.camera_changed(True)
    app.homey_set.results.append(OSError("timed out"))
    app.camera_changed(False)
    assert state(app) == (False, True, "blink", "Turn off")


def test_camera_on_while_light_already_on_sends_nothing(app):
    app.toggle()
    app.camera_changed(True)
    assert app.homey_set.calls == [True]


def test_pending_request_disables_toggle_and_stale_result_is_dropped(app, monkeypatch):
    queued = []
    monkeypatch.setattr(module.OnAir, "background", lambda self, work, done: queued.append((work, done)))
    app.camera_changed(True)
    assert app.menuToggle.title == "Turning light on…"
    assert app.menuToggle.callback is None
    app.camera_changed(False)  # supersedes the on request
    for work, done in queued:
        done(work())
    assert state(app) == (False, False, "idle", "Turn on")


def test_not_configured_sends_nothing(app):
    app.args.device = None
    app.camera_changed(True)
    assert app.homey_set.calls == []
    assert state(app) == (True, False, "steady", "Retry turning on light")
    assert app.menuStatus.title == "Homey: choose a light"


def test_blocked_from_camera_sets_status_without_dialog(app, monkeypatch):
    monkeypatch.setattr(module, "local_network_blocked", lambda: True)
    app.homey_set.results.append(UNREACHABLE)
    app.camera_changed(True)
    assert app.help_shown == 0
    assert app.menuStatus.title.startswith("Homey: blocked by macOS")
    assert app.menuStatus.callback is app.show_local_network_help


def test_blocked_from_menu_shows_dialog(app, monkeypatch):
    monkeypatch.setattr(module, "local_network_blocked", lambda: True)
    app.homey_set.results.append(UNREACHABLE)
    app.toggle()
    assert app.help_shown == 1


def test_blocked_status_survives_saving_settings_until_homey_answers(app, monkeypatch):
    monkeypatch.setattr(module, "local_network_blocked", lambda: True)
    app.homey_set.results.append(UNREACHABLE)
    app.camera_changed(True)
    app.update_status()  # what Save in Settings does
    assert app.menuStatus.title.startswith("Homey: blocked by macOS")
    app.toggle()
    assert app.menuStatus.title == "Homey: connected"
    assert not app.blocked


def test_blink_alternates(app):
    app.camera_changed(True)
    icons = []
    for _ in range(4):
        app._tick(None)
        icons.append(app.app.icon)
    assert len(set(icons)) == 2


class FakeSocket:
    error: OSError | None = None
    sent: list = []

    def __init__(self, *args):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def sendto(self, data, address):
        FakeSocket.sent.append((data, address))
        if FakeSocket.error is not None:
            raise FakeSocket.error


@pytest.mark.parametrize(
    "error, blocked",
    [
        (None, False),
        (OSError(errno.EHOSTUNREACH, "No route to host"), True),
        (OSError(errno.ENETUNREACH, "Network is unreachable"), False),
        (OSError(errno.EACCES, "Permission denied"), False),
    ],
)
def test_local_network_blocked(monkeypatch, error, blocked):
    FakeSocket.error, FakeSocket.sent = error, []
    monkeypatch.setattr(socket, "socket", FakeSocket)
    assert module.local_network_blocked() is blocked
    assert FakeSocket.sent[0][1] == ("224.0.0.251", 5353)


def test_local_network_blocked_survives_socket_creation_failure(monkeypatch):
    def fail(*args):
        raise OSError(errno.EMFILE, "Too many open files")

    monkeypatch.setattr(socket, "socket", fail)
    assert module.local_network_blocked() is False


def test_homey_ptr_query_is_valid_dns():
    from zeroconf import DNSIncoming

    message = DNSIncoming(module._HOMEY_PTR_QUERY)
    assert message.valid
    [question] = message.questions
    assert (question.name, question.type, question.class_) == ("_homey._tcp.local.", 12, 1)
