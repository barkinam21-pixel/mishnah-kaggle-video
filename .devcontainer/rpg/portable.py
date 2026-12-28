"""Build the optional offline x64 Windows runtime from pinned upstream packages.

python portable.py CACHE RUNTIME_DIR --fetch    # fetch missing official archives
python portable.py CACHE RUNTIME_DIR            # offline build from existing cache
python portable.py CACHE RUNTIME_DIR --bundle BRIDGE_DIR OUTPUT.zip

Chrome is supplied by the system. No global install, pip or administrator rights.
"""
import argparse
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ARCHIVES = {
    'python.zip': ('76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0',
                   'https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip'),
    'greenlet-3.5.6-cp313-cp313-win_amd64.whl': ('5b602b4201b965a8354d74e232364a66ff243dd142e350d035f46169bb36e13d',
        '86/da/b7669b09586365654083a62bd0724cf06cb74bd5085a15cdd161271f992f/'),
    'typing_extensions-4.16.0-py3-none-any.whl': ('481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8',
        '49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/'),
    'playwright-1.55.0-py3-none-win_amd64.whl': ('7eb5956473ca1951abb51537e6a0da55257bb2e25fc37c2b75af094a5c93736c',
        '46/4f/9ba607fa94bb9cee3d4beb1c7b32c16efbfc9d69d5037fa85d10cafc618b/'),
    'pyee-13.0.1-py3-none-any.whl': ('af2f8fede4171ef667dfded53f96e2ed0d6e6bd7ee3bb46437f77e3b57689228',
        'a0/c4/b4d4827c93ef43c01f599ef31453ccc1c132b353284fc6c87d535c233129/'),
}

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def build(cache, runtime, fetch=False):
    if runtime.exists():
        raise FileExistsError(runtime)
    cache.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=runtime.parent) as tmp:
        temp=Path(tmp)/'runtime'
        for name,(expected,location) in ARCHIVES.items():
            file=cache/name
            if fetch and not file.exists():
                url=location if name=='python.zip' else 'https://files.pythonhosted.org/packages/'+location+name
                scratch=Path(tmp)/name
                with urlopen(url,timeout=60) as response, scratch.open('xb') as dest:
                    while block:=response.read(256*1024):
                        dest.write(block)
                        if dest.tell()>64*1024*1024:
                            raise ValueError('Unexpected archive size')
                if digest(scratch)!=expected:
                    raise ValueError(name)
                scratch.rename(file)
            if digest(file)!=expected:
                raise ValueError('Invalid package: '+name)
            print('Verified',name,flush=True)
            with ZipFile(file) as z:
                z.extractall(temp if name=='python.zip' else temp/'Lib/site-packages')
        (temp/'python313._pth').write_bytes(b'python313.zip\n.\nLib/site-packages\nimport site\n')
        temp.rename(runtime)

def bundle(runtime,bridge,output):
    from package import package
    with TemporaryDirectory(dir=output.parent) as folder:
        target=Path(folder)/'build.zip'
        package(bridge,target)
        with ZipFile(target,'a') as z:
            for file in sorted(runtime.rglob('*')):
                if file.is_file():
                    entry=ZipInfo('runtime/'+file.relative_to(runtime).as_posix())
                    z.writestr(entry,file.read_bytes(),compress_type=ZIP_DEFLATED)
        with ZipFile(target) as z:
            if z.testzip() or len(z.namelist())!=len(set(z.namelist())):
                raise ValueError('Runtime readback failed')
        if output.exists():
            raise FileExistsError(output)
        os.rename(target,output)
    print(digest(output),output)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('cache',type=Path)
    parser.add_argument('runtime',type=Path)
    parser.add_argument('--fetch',action='store_true')
    parser.add_argument('--bundle',nargs=2,type=Path)
    args=parser.parse_args()
    build(args.cache,args.runtime,args.fetch)
    if args.bundle:
        bundle(args.runtime,*args.bundle)
