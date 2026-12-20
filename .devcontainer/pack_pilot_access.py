"""Build a reproducible access-only ZIP. Never include profiles or server data."""
from pathlib import Path
import hashlib, json, zipfile, sys
ROOT=Path(__file__).resolve().parent
def build(out):
    parts={f:(ROOT/f).read_bytes() for f in ('pilot_launch.py','pilot_switch.py','pilot_owner.py','pilot_quota.py','HERMES-ACCESS-HE.md')}
    parts['Open.url']=b'[InternetShortcut]\r\nURL=https://fluffy-disco-xr9x5v466q99h9qw-8765.app.github.dev/entry\r\n'
    parts['Install.cmd']=(ROOT/'install_hermes.cmd').read_bytes()
    parts['Hermes.cmd']=b'@echo off\r\nsetlocal\r\ncd /d "%~dp0"\r\npy -3 -I pilot_launch.py\r\nif errorlevel 1 pause\r\n'
    for folder in ('Edge','Firefox'):
        for name in ('access.js','launch.js','open.js','start.html','manifest.json'):
            data=(ROOT/'hermes_access'/name).read_bytes()
            if folder=='Firefox' and name=='manifest.json':
                manifest=json.loads(data)
                manifest['background']={'scripts':['open.js']}
                manifest['browser_specific_settings']={'gecko':{'id':'hermes-owner-access@local.invalid','strict_min_version':'140.0','data_collection_permissions':{'required':['none']}},'gecko_android':{'strict_min_version':'142.0'}}
                data=json.dumps(manifest,ensure_ascii=False,indent=2).encode()
            parts[folder+'/'+name]=data
    parts['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(parts.items())).encode()
    with zipfile.ZipFile(out,'x') as archive:
        for name,data in sorted(parts.items()):archive.writestr(zipfile.ZipInfo(name),data,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(out) as archive:
        assert archive.testzip() is None and set(archive.namelist())==set(parts)
        for name,data in parts.items():assert archive.read(name)==data
    print(hashlib.sha256(Path(out).read_bytes()).hexdigest())
if __name__=='__main__':build(sys.argv[1])
