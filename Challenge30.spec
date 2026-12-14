# Windows ve Mac: python -m PyInstaller --noconfirm Challenge30.spec
# Mac'te sonuç dist/Challenge30.app (GitHub Actions .github/workflows/derle.yml ile de üretilir).
from PyInstaller.utils.hooks import collect_data_files
import os
import sys
import re

datas = collect_data_files('challenge30')
datas += [('licenses', 'licenses'), ('THIRD-PARTY-NOTICES.md', '.'), ('README.md', '.'), ('ASSET-NOTES.md', '.'), ('DELIVERY.md', '.'), ('REVIEW-v1.2.2.md', '.'), ('REVIEW-v1.2.3.md', '.'), ('REVIEW-v1.3.0.md', '.'), ('REVIEW-v1.3.1.md', '.'), ('REVIEW-v1.4.0.md', '.'), ('REVIEW-v1.4.1.md', '.'), ('REVIEW-v1.5.0.md', '.'), ('REVIEW-v1.5.1.md', '.'), ('REVIEW-v1.6.0.md', '.'), ('REVIEW-v1.7.0.md', '.')]
a = Analysis(['launcher.py'], pathex=['.'], binaries=[], datas=datas,
             hiddenimports=['PySide6.QtSvg'],
             excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtWebEngineQuick',
                       'PySide6.QtPdf','PySide6.QtPdfWidgets','PySide6.QtQml','PySide6.QtQuick',
                       'PySide6.QtQuickWidgets','PySide6.QtMultimedia','PySide6.QtMultimediaWidgets',
                       'matplotlib','scipy','IPython','pytest','PIL','tkinter'],
             noarchive=False)
# Windows 11 supplies the unversioned ICU API required by Qt 6.12. Some
# Python distributions put an unrelated, version-suffixed ICU on PATH;
# collecting it would shadow the OS library and prevent QtCore from loading.
a.binaries = [b for b in a.binaries if os.path.basename(b[0]).lower() != 'icuuc.dll'
              and not os.path.basename(b[0]).lower().startswith('icudt')]
pyz = PYZ(a.pure)
MAC = sys.platform == 'darwin'
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', open('challenge30/__init__.py', encoding='utf-8').read()).group(1)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Challenge30',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=bool(os.environ.get('CHALLENGE30_DEBUG')), icon='challenge30/assets/icon.icns' if MAC else 'challenge30/assets/icon.ico',
          version=None if MAC else 'scripts/version_info.txt', target_arch=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Challenge30')
if MAC:
    app = BUNDLE(coll, name='Challenge30.app', icon='challenge30/assets/icon.icns',
                 bundle_identifier='com.challenge30.app',
                 info_plist={'CFBundleDisplayName': 'Challenge 30', 'CFBundleName': 'Challenge 30',
                             'CFBundleShortVersionString': VERSION, 'CFBundleVersion': VERSION,
                             'NSHighResolutionCapable': True, 'LSMinimumSystemVersion': '12.0',
                             'LSApplicationCategoryType': 'public.app-category.productivity'})
