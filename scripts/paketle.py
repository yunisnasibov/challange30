"""Derlenen uygulamayı ZIP'e koyar (yollar her zaman '/' ile; Windows'un ters eğik çizgisi değil).

Kullanım: python scripts/paketle.py <klasör ya da .app> <çıktı.zip>
"""
import os
import sys
import zipfile
from pathlib import Path


def main(source: str, target: str) -> None:
    root = Path(source).resolve()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(root.rglob("*")):
            name = (Path(root.name) / path.relative_to(root)).as_posix()
            if path.is_symlink():
                # Mac paketindeki çerçeve bağlantıları bağlantı olarak kalır.
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o120777 << 16)
                archive.writestr(info, os.readlink(path))
            elif path.is_dir():
                continue
            else:
                info = zipfile.ZipInfo.from_file(path, name)
                info.create_system = 3
                info.external_attr = (path.stat().st_mode & 0xFFFF) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(path, "rb") as handle:
                    archive.writestr(info, handle.read())
    print(f"{target}: {Path(target).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
