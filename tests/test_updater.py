"""1.9: uygulama içi güncelleme (GitHub Releases)."""
import io
import zipfile
from pathlib import Path

import pytest

from challenge30 import updater


def release(tag="v1.9.1", names=("Challenge30-Windows.zip", "Challenge30-Mac.zip", "Challenge30-Mac-Intel.zip")):
    return {"tag_name": tag, "html_url": "https://github.com/x/y/releases/tag/" + tag, "body": "notlar",
            "assets": [{"name": n, "size": 10, "browser_download_url": f"https://example.invalid/{n}"} for n in names]}


def test_versions_compare_as_numbers():
    assert updater.parse_version("v1.10.0") > updater.parse_version("1.9.9")
    assert updater.parse_version("v2") == (2, 0, 0)
    assert updater.parse_version("1.8") < updater.parse_version("1.8.1")


def test_platform_picks_its_own_package():
    assert updater.asset_names("Windows", "AMD64") == ["Challenge30-Windows.zip"]
    assert updater.asset_names("Darwin", "arm64") == ["Challenge30-Mac.zip", "Challenge30-Mac-Intel.zip"]
    assert updater.asset_names("Darwin", "x86_64") == ["Challenge30-Mac-Intel.zip"]
    assert updater.asset_names("Linux", "x86_64") == []


def test_check_reports_newer_release_and_the_right_asset():
    found = updater.check("1.9.0", fetch=lambda url: release(), names=["Challenge30-Mac.zip", "Challenge30-Mac-Intel.zip"])
    assert found["newer"] and found["latest"] == "1.9.1" and found["asset"]["name"] == "Challenge30-Mac.zip"
    # Apple Silicon paketi yoksa Intel paketi seçilir.
    found = updater.check("1.9.0", fetch=lambda url: release(names=("Challenge30-Mac-Intel.zip",)),
                          names=["Challenge30-Mac.zip", "Challenge30-Mac-Intel.zip"])
    assert found["asset"]["name"] == "Challenge30-Mac-Intel.zip"
    same = updater.check("1.9.1", fetch=lambda url: release(), names=["Challenge30-Windows.zip"])
    assert not same["newer"]
    older = updater.check("2.0.0", fetch=lambda url: release(), names=["Challenge30-Windows.zip"])
    assert not older["newer"]


def make_zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_download_checks_size_and_zip(tmp_path):
    data = make_zip({"Challenge30/Challenge30.exe": b"exe", "Challenge30/_internal/a.dll": b"x"})
    seen = []
    path = updater.download({"name": "Challenge30-Windows.zip", "url": "https://example.invalid/w.zip", "size": len(data)},
                            tmp_path, progress=lambda got, total: seen.append((got, total)),
                            opener=lambda request, timeout: Response(data))
    assert path.read_bytes() == data and seen[-1] == (len(data), len(data))
    with pytest.raises(ValueError, match="eksik"):
        updater.download({"name": "x.zip", "url": "https://example.invalid/u.zip", "size": len(data) + 5}, tmp_path,
                         opener=lambda request, timeout: Response(data))
    with pytest.raises(zipfile.BadZipFile):
        updater.download({"name": "y.zip", "url": "https://example.invalid/u.zip", "size": 3}, tmp_path, opener=lambda request, timeout: Response(b"abc"))


def test_install_target_only_for_packaged_app(tmp_path):
    assert updater.install_target(frozen=False) is None
    folder = tmp_path / "Challenge30"
    (folder / "_internal").mkdir(parents=True)
    assert updater.install_target(str(folder / "Challenge30.exe"), frozen=True, system="Windows") == folder
    app = "/Users/y/Applications/Challenge30.app/Contents/MacOS/Challenge30"
    assert updater.install_target(app, frozen=True, system="Darwin") == Path("/Users/y/Applications/Challenge30.app")


def test_windows_script_waits_mirrors_and_restarts(tmp_path):
    package = tmp_path / "Challenge30-Windows.zip"
    package.write_bytes(make_zip({"Challenge30/Challenge30.exe": b"exe", "Challenge30/_internal/a.dll": b"x"}))
    target = tmp_path / "kurulum"
    command = updater.prepare(package, target, 4242, work=tmp_path / "is", system="Windows")
    script = Path(command[-1]).read_text(encoding="utf-8-sig")
    assert command[0] == "powershell.exe" and "-File" in command and "Hidden" in command
    assert "Wait-Process -Id 4242" in script and "/MIR" in script and str(target / "Challenge30.exe") in script
    assert "find" not in script.lower().replace("findstr", "")          # boru/klavye bekleyen komut yok
    assert (tmp_path / "is" / "yeni" / "Challenge30" / "Challenge30.exe").is_file()
    broken = tmp_path / "bos.zip"
    broken.write_bytes(make_zip({"baska/dosya.txt": b"x"}))
    with pytest.raises(ValueError, match="Challenge30.exe"):
        updater.prepare(broken, target, 1, work=tmp_path / "is2", system="Windows")


def test_mac_script_swaps_the_app_and_rolls_back_on_failure(tmp_path):
    package = tmp_path / "Challenge30-Mac.zip"
    package.write_bytes(b"zip")
    target = Path("/Users/y/Applications/Challenge30.app")
    command = updater.prepare(package, target, 77, work=tmp_path / "is", system="Darwin")
    script = Path(command[-1]).read_text(encoding="utf-8")
    assert command[0] == "/bin/sh"
    assert "kill -0 77" in script and "ditto -x -k" in script and f'mv "{target}.eski" "{target}"' in script
    assert f'/usr/bin/open "{target}"' in script


def test_python_connection_failure_falls_back_to_system_curl(monkeypatch):
    calls = []

    def broken(request, timeout):
        raise FileNotFoundError(2, "No such file or directory")
    monkeypatch.setattr(updater.urllib.request, "urlopen", broken)
    monkeypatch.setattr(updater, "_curl", lambda args, timeout: calls.append(args) or b'{"tag_name": "v2.0.0", "assets": []}')
    assert updater._fetch_json(updater.LATEST_URL)["tag_name"] == "v2.0.0"
    assert calls and calls[0][-1] == updater.LATEST_URL

    def curl_fails(args, timeout):
        raise OSError("curl 6: bağlantı yok")
    monkeypatch.setattr(updater, "_curl", curl_fails)
    with pytest.raises(OSError, match="curl 6"):
        updater._fetch_json(updater.LATEST_URL)


def test_download_falls_back_to_curl_and_still_verifies(monkeypatch, tmp_path):
    data = make_zip({"Challenge30/Challenge30.exe": b"exe"})

    def broken(request, timeout):
        raise OSError(2, "No such file or directory")
    monkeypatch.setattr(updater.urllib.request, "urlopen", broken)

    def curl(args, timeout):
        Path(args[1]).write_bytes(data)
        return b""
    monkeypatch.setattr(updater, "_curl", curl)
    path = updater.download({"name": "w.zip", "url": "https://example.invalid/w.zip", "size": len(data)}, tmp_path,
                            opener=updater.urllib.request.urlopen)
    assert path.read_bytes() == data
