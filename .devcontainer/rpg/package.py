"""Bundle only player code and a verified MIT bridge supplied separately.

Use https://github.com/K-ame/rpgmaker-ai-bridge at
3249dd1bcc444de3e8fd91adf56795d1d6964403 for the bridge directory.
Build with python package.py BRIDGE_DIRECTORY Hermes-RPG-Windows.zip
Extract outside the game directory. Start.cmd resumes, Choose.cmd switches games.
On Windows the launcher needs Chrome and Python 3.11 with the py launcher.
For a disposable test use python test_engine.py GAME BRIDGE_DIRECTORY/plugin/MV_AI_Bridge.js
with Playwright 1.55.0 installed and a neutral game containing maps 1 and 3.
"""
import argparse
import hashlib
from pathlib import Path
import zipfile
from player import BRIDGE_SHA,HERE

SOURCES=('evidence.js','puzzle.js','mission.js','travel.js','access.js','decisions.js','runner.js','planner.js','player.py','Start.cmd','Choose.cmd')
LICENSE_SHA='e4b9b09df7499793227deb04d504fe8f878958c2e12d3386d749c6dec0828003'

def package(bridge,output,stage=False):
    files={name:(HERE/name).read_bytes() for name in SOURCES}
    for name in ('Start.cmd','Choose.cmd'):
        files[name]=files[name].replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
    for name,path,expected in [('Bridge-LICENSE.txt','LICENSE',LICENSE_SHA),
                               ('MV_AI_Bridge.js','plugin/MV_AI_Bridge.js',BRIDGE_SHA)]:
        data=(bridge/path).read_bytes().replace(b'\r\n',b'\n')
        if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Unverified upstream '+path)
        if not stage or path=='LICENSE':files[name]=data
    with zipfile.ZipFile(output,'x') as archive:
        for name,data in files.items():
            archive.writestr(zipfile.ZipInfo(name),data,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() or {name:archive.read(name) for name in archive.namelist()}!=files:
            raise ValueError('Readback failed')
    print(hashlib.sha256(output.read_bytes()).hexdigest(),output)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('bridge',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--stage',action='store_true',help='Use the existing bridge on the target device')
    args=parser.parse_args()
    package(args.bridge,args.output,args.stage)
