"""Windows başlangıcı, veri dizini ve uygulama kaynakları."""
import os
import sys
from pathlib import Path

def data_directory():
    if os.name=='nt': base=Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData'/'Local'))
    else: base=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local'/'share'))
    result=base/'Challenge30'; result.mkdir(parents=True,exist_ok=True); return result

def asset_path(name):return Path(__file__).parent/'assets'/name

def set_windows_startup(enabled):
    if os.name!='nt':
        if enabled:raise ValueError('Otomatik başlangıç yalnızca Windows üzerinde kullanılabilir.')
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
        if enabled:
            if getattr(sys,'frozen',False): command=f'"{sys.executable}" --tray'
            else: command=f'"{sys.executable}" "{Path(__file__).resolve().parent.parent / "launcher.py"}" --tray'
            winreg.SetValueEx(key,'Challenge30',0,winreg.REG_SZ,command)
        else:
            try:winreg.DeleteValue(key,'Challenge30')
            except FileNotFoundError:pass

def grouped_sessions(rows):
    """Görünümde ardışık güvenli kayıt parçalarını birleştirir; veri değişmez."""
    from datetime import datetime
    result=[]
    for row in sorted(rows,key=lambda s:s.get('start',s.get('started_at',''))):
        row=dict(row); row.setdefault('start',row.get('started_at','')); row.setdefault('end',row.get('ended_at',''))
        row.setdefault('seconds',row.get('duration_seconds',0)); row['ids']=[row['id']]
        previous=result[-1] if result else None
        gap=999
        if previous:
            try:gap=(datetime.fromisoformat(row['start'])-datetime.fromisoformat(previous['end'])).total_seconds()
            except (ValueError,TypeError):pass
        if previous and previous['challenge_id']==row['challenge_id'] and previous.get('note','')==row.get('note','') and 0<=gap<=2:
            previous['end']=row['end']; previous['seconds']+=row['seconds']; previous['ids'].append(row['id'])
        else:result.append(row)
    return list(reversed(result))
