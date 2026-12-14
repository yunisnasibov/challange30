"""Uygulama içi güncelleme: GitHub Releases'ta yeni sürüm var mı, varsa indir ve yerine koy.

Akış
----
1. :func:`check` en son Release'i okur (``releases/latest``), sürüm numarasını bu
   kurulumla karşılaştırır ve bu bilgisayara uygun paketi seçer:
   Windows → ``Challenge30-Windows.zip``, Apple Silicon Mac → ``Challenge30-Mac.zip``
   (yoksa Intel paketi), Intel Mac → ``Challenge30-Mac-Intel.zip``.
2. :func:`download` paketi geçici klasöre indirir; boyut ve ZIP bütünlüğü doğrulanır.
3. :func:`prepare` küçük bir yardımcı betik yazar. Uygulama kapanınca betik eski
   dosyaların yerine yenilerini koyar ve uygulamayı yeniden açar. Veriler
   (``%LOCALAPPDATA%`` / ``~/Library/Application Support``) hiç değişmez.

Yalnız paketlenmiş (PyInstaller) kurulum kendini günceller; kaynak koddan
çalışırken :func:`install_target` ``None`` döndürür.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

LOGGER = logging.getLogger(__name__)
REPO = "yunisnasibov/challange30"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
TIMEOUT = 15


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.9.0' / '1.9' → (1, 9, 0). Sayı olmayan kısım yok sayılır."""
    numbers = [int(part) for part in re.findall(r"\d+", str(text))[:3]]
    while len(numbers) < 3:
        numbers.append(0)
    return tuple(numbers)


def _system() -> str:
    """'Windows' / 'Darwin' / 'Linux' — platform.system() gibi alt süreç ya da WMI sorgusu çalıştırmadan."""
    if sys.platform.startswith("win"):
        return "Windows"
    return "Darwin" if sys.platform == "darwin" else "Linux"


def asset_names(system: str | None = None, machine: str | None = None) -> list[str]:
    """Bu bilgisayar için uygun paket adları, tercih sırasıyla."""
    system = system or _system()
    if system == "Windows":
        return ["Challenge30-Windows.zip"]
    machine = (machine or platform.machine() or "").lower()
    if system == "Darwin":
        if machine in ("arm64", "aarch64"):
            return ["Challenge30-Mac.zip", "Challenge30-Mac-Intel.zip"]   # Intel paketi Rosetta ile çalışır
        return ["Challenge30-Mac-Intel.zip"]
    return []


def _curl(args: list[str], timeout: int) -> bytes:
    """Sistemin curl'ü (Windows 10/11 ve macOS'ta hazır gelir): Python'un bağlantısı çalışmazsa yedek yol."""
    executable = shutil.which("curl") or ("C:\\Windows\\System32\\curl.exe" if os.name == "nt" else "/usr/bin/curl")
    flags = 0x08000000 if os.name == "nt" else 0          # CREATE_NO_WINDOW: siyah pencere açılmaz
    result = subprocess.run([executable, "-fsSL", "--max-time", str(timeout), "-A", "Challenge30-guncelleme", *args],
                            capture_output=True, timeout=timeout + 10, creationflags=flags)
    if result.returncode != 0:
        raise OSError(f"curl {result.returncode}: {result.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return result.stdout


def _fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "Challenge30-guncelleme"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as first:
        LOGGER.warning("GitHub'a Python ile ulaşılamadı (%s); curl deneniyor", first, exc_info=True)
        try:
            return json.loads(_curl(["-H", "Accept: application/vnd.github+json", url], TIMEOUT).decode("utf-8"))
        except Exception as second:
            raise OSError(f"{first} / curl: {second}") from second


def check(current: str, fetch: Callable[[str], dict] = _fetch_json,
          names: list[str] | None = None) -> dict[str, Any]:
    """En son sürümü sorar. Dönen sözlük:

    ``latest`` (sürüm metni), ``newer`` (bu kurulumdan yeni mi), ``asset`` (indirilecek
    paket: name, url, size; uygun paket yoksa None), ``notes``, ``page``.
    """
    release = fetch(LATEST_URL)
    tag = str(release.get("tag_name") or "")
    latest = ".".join(str(n) for n in parse_version(tag))
    assets = {a.get("name"): a for a in release.get("assets") or [] if isinstance(a, dict)}
    chosen = None
    for name in names if names is not None else asset_names():
        if name in assets and assets[name].get("browser_download_url"):
            item = assets[name]
            chosen = {"name": name, "url": item["browser_download_url"], "size": int(item.get("size") or 0)}
            break
    return {"latest": latest, "tag": tag, "newer": parse_version(tag) > parse_version(current),
            "asset": chosen, "notes": str(release.get("body") or ""), "page": release.get("html_url") or RELEASES_PAGE}


def download(asset: dict, folder: Path, progress: Callable[[int, int], None] | None = None,
             opener: Callable[..., Any] = urllib.request.urlopen) -> Path:
    """Paketi indirir, boyutunu ve ZIP bütünlüğünü doğrular."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / asset["name"]
    request = urllib.request.Request(asset["url"], headers={"User-Agent": "Challenge30-guncelleme"})
    received = 0
    expected = int(asset.get("size") or 0)
    try:
        with opener(request, timeout=60) as response, open(target, "wb") as handle:
            while True:
                chunk = response.read(1 << 16)
                if not chunk:
                    break
                handle.write(chunk)
                received += len(chunk)
                if progress:
                    progress(received, expected)
    except (OSError, urllib.error.URLError) as first:
        if opener is not urllib.request.urlopen:
            raise
        LOGGER.warning("Paket Python ile indirilemedi (%s); curl deneniyor", first, exc_info=True)
        _curl(["-o", str(target), asset["url"]], 600)
        received = target.stat().st_size
        if progress:
            progress(received, expected)
    if expected and received != expected:
        raise ValueError(f"İndirme eksik kaldı ({received} / {expected} bayt).")
    with zipfile.ZipFile(target) as archive:
        broken = archive.testzip()
        if broken:
            raise ValueError(f"İndirilen pakette bozuk dosya var: {broken}")
    return target


def install_target(executable: str | None = None, frozen: bool | None = None,
                   system: str | None = None) -> Path | None:
    """Yerine konacak kurulum: Windows'ta exe'nin klasörü, Mac'te .app paketi."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if not frozen:
        return None
    executable = Path(executable or sys.executable)
    system = system or _system()
    if system == "Darwin":
        app = executable.parents[2]
        return app if app.suffix == ".app" else None
    folder = executable.parent
    return folder if (folder / "_internal").is_dir() or system != "Windows" else None


def prepare(package: Path, target: Path, pid: int, work: Path | None = None,
            system: str | None = None) -> list[str]:
    """Yerine koyma betiğini yazar; çalıştırılacak komutu döndürür (uygulama kapanınca iş görür)."""
    system = system or _system()
    work = Path(work or tempfile.mkdtemp(prefix="challenge30-guncelleme-"))
    work.mkdir(parents=True, exist_ok=True)
    log = work / "guncelleme.log"
    if system == "Windows":
        unpacked = work / "yeni"
        with zipfile.ZipFile(package) as archive:
            archive.extractall(unpacked)
        source = unpacked / "Challenge30"
        if not (source / "Challenge30.exe").is_file():
            raise ValueError("Pakette Challenge30.exe bulunamadı.")
        # PowerShell: Wait-Process ile uygulamanın kapanmasını bekler (cmd'deki tasklist | find gibi
        # boru gerektirmez; 1.9.1'de find.exe klavye bekleyip takılmıştı). Pencere açılmaz.
        def quoted(path: Path) -> str:
            return "'" + str(path).replace("'", "''") + "'"
        script = work / "guncelle.ps1"
        script.write_text("\r\n".join([
            "$ErrorActionPreference = 'Continue'",
            f"$log = {quoted(log)}",
            "'Challenge 30 guncellemesi' | Out-File -FilePath $log -Encoding utf8",
            f"try {{ Wait-Process -Id {int(pid)} -Timeout 180 -ErrorAction Stop }} catch {{ }}",
            "Start-Sleep -Seconds 1",
            # /MIR: kurulum klasörü yeni paketin aynısı olur (yalnız uygulama dosyaları; veriler başka yerde).
            f"& robocopy {quoted(source)} {quoted(target)} /MIR /R:5 /W:1 /NP /NJH /NJS | Out-File -FilePath $log -Append -Encoding utf8",
            "if ($LASTEXITCODE -ge 8) { 'HATA' | Out-File -FilePath $log -Append -Encoding utf8 }"
            " else { 'BASARILI' | Out-File -FilePath $log -Append -Encoding utf8 }",
            f"Start-Process -FilePath {quoted(target / 'Challenge30.exe')}",
        ]) + "\r\n", encoding="utf-8-sig")
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-WindowStyle", "Hidden", "-File", str(script)]
    if system == "Darwin":
        script = work / "guncelle.sh"
        script.write_text("\n".join([
            "#!/bin/sh",
            f'LOG="{log}"',
            'echo "Challenge 30 guncellemesi" > "$LOG"',
            f"while kill -0 {pid} 2>/dev/null; do sleep 1; done",
            f'/usr/bin/ditto -x -k "{package}" "{work}/yeni" >> "$LOG" 2>&1 || exit 1',
            f'[ -d "{work}/yeni/Challenge30.app" ] || {{ echo "HATA: paket bos" >> "$LOG"; exit 1; }}',
            f'rm -rf "{target}.eski"',
            f'mv "{target}" "{target}.eski" && mv "{work}/yeni/Challenge30.app" "{target}" '
            f'&& rm -rf "{target}.eski" && echo BASARILI >> "$LOG" '
            f'|| {{ mv "{target}.eski" "{target}"; echo HATA >> "$LOG"; }}',
            f'/usr/bin/xattr -dr com.apple.quarantine "{target}" 2>/dev/null',
            f'/usr/bin/open "{target}"',
        ]) + "\n", encoding="utf-8")
        script.chmod(0o755)
        return ["/bin/sh", str(script)]
    raise ValueError("Bu sistemde uygulama içi güncelleme yok.")


def launch(command: list[str]) -> None:
    """Betiği uygulamadan bağımsız başlatır (uygulama kapanınca çalışmaya devam eder)."""
    if os.name == "nt":
        # Gizli bir konsol (NO_WINDOW) alt komutlara da geçer; DETACHED olursa robocopy gibi
        # komutlar kendi görünür penceresini açar. NEW_PROCESS_GROUP: uygulama kapanınca sürer.
        flags = 0x00000200 | 0x08000000
        subprocess.Popen(command, creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(command, start_new_session=True, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cleanup_old(folder: Path | None = None) -> None:
    """Önceki güncellemelerden kalan geçici klasörleri temizler."""
    root = Path(folder or tempfile.gettempdir())
    for path in root.glob("challenge30-guncelleme-*"):
        shutil.rmtree(path, ignore_errors=True)
