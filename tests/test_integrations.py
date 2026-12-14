"""Windows integration checks without touching the real startup registry."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from challenge30 import integrations


class FakeRegistry:
    HKEY_CURRENT_USER = object()
    REG_SZ = 1

    def __init__(self, *, missing=False):
        self.missing = missing
        self.opens = []
        self.values = []
        self.deletes = []
        self.key = object()
        self.closed = 0

    @contextmanager
    def CreateKey(self, root, path):
        self.opens.append((root, path))
        try:
            yield self.key
        finally:
            self.closed += 1

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values.append((key, name, reserved, kind, value))

    def DeleteValue(self, key, name):
        self.deletes.append((key, name))
        if self.missing:
            raise FileNotFoundError(name)


@pytest.fixture
def registry(monkeypatch):
    fake = FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(integrations, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(integrations, "IS_MAC", False)              # Mac'te çalışan testte de Windows yolu
    return fake


def test_source_startup_uses_absolute_quoted_launcher_and_tray_flag(registry, monkeypatch):
    executable = r"C:\Python Installation\python.exe"
    monkeypatch.setattr(integrations, "sys", SimpleNamespace(executable=executable, frozen=False))
    integrations.set_windows_startup(True)
    expected_launcher = Path(integrations.__file__).resolve().parent.parent / "launcher.py"
    assert expected_launcher.is_absolute() and expected_launcher.is_file()
    assert registry.values == [
        (registry.key, "Challenge30", 0, registry.REG_SZ,
         f'"{executable}" "{expected_launcher}" --tray')
    ]
    assert registry.opens == [
        (registry.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
    ]
    assert registry.closed == 1


def test_frozen_startup_uses_quoted_executable_and_tray_flag(registry, monkeypatch):
    executable = r"C:\Program Files\Challenge 30\Challenge30.exe"
    monkeypatch.setattr(integrations, "sys", SimpleNamespace(executable=executable, frozen=True))
    integrations.set_windows_startup(True)
    assert registry.values[0][-1] == f'"{executable}" --tray'
    assert registry.closed == 1


def test_startup_disable_removes_only_owned_value(registry):
    integrations.set_windows_startup(False)
    assert registry.deletes == [(registry.key, "Challenge30")]
    assert registry.values == []
    assert registry.closed == 1


def test_startup_disable_is_idempotent_when_value_is_absent(registry):
    registry.missing = True
    integrations.set_windows_startup(False)
    integrations.set_windows_startup(False)
    assert registry.deletes == [(registry.key, "Challenge30")] * 2
    assert registry.closed == 2


def test_startup_access_error_is_not_silently_ignored(registry, monkeypatch):
    def denied(key, name):
        raise PermissionError("Kayıt defteri erişimi reddedildi.")

    monkeypatch.setattr(registry, "DeleteValue", denied)
    with pytest.raises(PermissionError):
        integrations.set_windows_startup(False)
    assert registry.closed == 1


def test_data_directory_uses_local_appdata_and_creates_application_folder(tmp_path, monkeypatch):
    local_appdata = tmp_path / "AppData" / "Local"
    monkeypatch.setattr(integrations, "os", SimpleNamespace(
        name="nt", environ={"LOCALAPPDATA": str(local_appdata)}
    ))
    result = integrations.data_directory()
    assert result == local_appdata / "Challenge30"
    assert result.is_dir()
    assert integrations.data_directory() == result


def test_linux_rejects_startup_enable_in_turkish(monkeypatch):
    monkeypatch.setattr(integrations, "os", SimpleNamespace(name="posix", environ={}))
    monkeypatch.setattr(integrations, "IS_MAC", False)
    with pytest.raises(ValueError, match="bu sistemde"):
        integrations.set_windows_startup(True)
    integrations.set_windows_startup(False)


def test_mac_login_start_writes_and_removes_a_launch_agent(monkeypatch, tmp_path):
    import plistlib
    agent = tmp_path / "LaunchAgents" / "com.challenge30.app.plist"
    monkeypatch.setattr(integrations, "IS_MAC", True)
    monkeypatch.setattr(integrations, "MAC_AGENT", agent)
    monkeypatch.setattr(integrations.sys, "frozen", True, raising=False)
    monkeypatch.setattr(integrations.sys, "executable", "/Applications/Challenge30.app/Contents/MacOS/Challenge30")
    integrations.set_windows_startup(True)
    with open(agent, "rb") as handle:
        plist = plistlib.load(handle)
    assert plist["ProgramArguments"] == ["/Applications/Challenge30.app/Contents/MacOS/Challenge30", "--tray"]
    assert plist["RunAtLoad"] is True and integrations.startup_title() == "Mac açılınca başlat"
    integrations.set_windows_startup(False)
    assert not agent.exists()
