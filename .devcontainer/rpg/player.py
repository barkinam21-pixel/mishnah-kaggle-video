"""Run a locally installed MV/MZ web build with isolated save slots and no game server."""
import argparse
from contextlib import contextmanager
import hashlib
import mimetypes
import tempfile
import os
from pathlib import Path
import shutil
import stat
from urllib.parse import urlsplit, unquote

HERE = Path(__file__).resolve().parent
ORIGIN = "https://hermes-rpg.invalid"
BRIDGE_SHA = "d348094f486abe4cd3940560566484509bb31b4c4c42b47334fa4aa15a06b8b2"
ROOTS = {"js", "css", "data", "fonts", "icon", "img", "audio", "movies", "effects"}
SUFFIXES = set((".js .css .json .woff .woff2 .eot .ttf .otf .png .jpg .jpeg .webp .ogg .m4a "
                ".webm .mp4 .rpgmvp .rpgmvo .rpgmvm .png_ .ogg_ .m4a_ .wasm .efkefc").split())
CSP = ("default-src 'self' blob: data:; script-src 'self' 'unsafe-eval' 'unsafe-inline'; "
       "style-src 'self' 'unsafe-inline'; connect-src 'self' blob: data:; "
       "object-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'; worker-src 'none'")


def asset(root, url):
    if not url.startswith(ORIGIN + '/'):
        return None
    name = unquote(urlsplit(url).path[1:])
    parts = name.split('/')
    live2d = parts[0]=='img' and Path(name).suffix.lower()=='.moc3'
    if not live2d and name != 'index.html' and not (parts[0] in ROOTS and Path(name).suffix.lower() in SUFFIXES):
        return None
    path = root
    try:
        for part in parts:
            if not part or part.startswith('.') or part.rstrip(' .') != part or any(c in part for c in '\\:\0'):
                return None
            path = path / part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
                return None
        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.resolve().is_relative_to(root):
            return path
    except (OSError, ValueError):
        pass
    return None


def game_root(folder):
    for root in (folder.resolve(), folder.resolve()/'www'):
        if root.is_symlink() or root.resolve()!=root:
            continue
        if (asset(root, ORIGIN+'/index.html') and asset(root, ORIGIN+'/data/System.json')
                and any(asset(root, ORIGIN+'/js/'+core) for core in ('rpg_core.js','rmmz_core.js'))):
            return root
    raise ValueError('לא נמצאה תיקיית משחק MV או MZ נתמכת.')


# Supply only numeric route metadata to the planner. It must also work with
# encrypted, missing and very large maps using the live bridge alone.
def catalog(root):
    import json
    remaining=96*1024*1024
    def read(name):
        nonlocal remaining
        file=asset(root,ORIGIN+'/data/'+name+'.json')
        if not file or file.stat().st_size>min(remaining,8*1024*1024):
            return None
        remaining-=file.stat().st_size
        return json.loads(file.read_text(encoding='utf-8-sig'))

    def page_info(page):
        conditions={k:v for k,v in page['conditions'].items()
                    if type(v) in (int,bool) or (k=='selfSwitchCh' and v in ('A','B','C','D'))}
        commands=[]
        for c in page['list']:
            if c['code']==108 and c['parameters']==['<projEffect:1>']:
                commands.append(dict(code=108,indent=int(c['indent']),parameters=[1]))
            elif c['code']==356 and c['parameters'] and str(c['parameters'][0]).strip().lower()=='worldmap':
                commands.append(dict(code=356,indent=int(c['indent']),parameters=[1]))
            elif c['code'] in (117,121,122,126,129,201,301,302,355,356,357):
                commands.append(dict(code=c['code'],indent=int(c['indent']),
                                     parameters=[v if type(v) is int and abs(v)<2**31 else None
                                                 for v in c['parameters'][:5]]))
        return dict(trigger=int(page['trigger']),conditions=conditions,list=commands)

    result={}
    errors=(OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError)
    try:
        maps=read('MapInfos')
        if not isinstance(maps,list):
            return {}
    except errors:
        return {}
    budget=2*1024*1024
    for i,info in enumerate(maps[:1000]):
        if not i or not info or remaining<=0:
            continue
        try:
            data=read(f'Map{i:03}')
            if not data:
                continue
            events=[]
            for event in data['events']:
                if not event or type(event['id']) is not int:
                    continue
                pages=[page_info(p) for p in event['pages']]
                if any(c['code'] in (108,117,121,122,126,129,201,356) for p in pages for c in p['list']):
                    events.append(dict(id=event['id'],pages=pages))
            size=len(json.dumps(events))
            if size<=budget and events:
                result[str(i)]=events
                budget-=size
        except errors:
            continue
    return result


def engine_rules(root):
    # Some MV builds implement exact quest stages via negative thresholds.
    # Detect the actual comparison, never assume it from a title or page.
    import re
    file=asset(root,ORIGIN+'/js/rpg_objects.js')
    if not file or file.stat().st_size>4*1024*1024:
        return {}
    body=''.join(file.read_text(encoding='utf8',errors='ignore').split())
    exact=re.search(r'if\(c\.variableValue<0\)\{(?:const|let|var)(\w{1,50})=Math\.abs\(c\.variableValue\);?'
                    r'if\(\1!={1,2}\$gameVariables\.value\(c\.variableId\)\)\{?returnfalse',body)
    if not exact:
        return {}
    rules={'negativeExact':True}
    zero=re.search(r'if\(c\.variableValue==0&&c\.switch1Id==(\d+)\)\{'
                   r'if\(\$gameVariables\.value\(c\.variableId\)!=0\)\{?returnfalse',body[exact.end():exact.end()+240])
    if zero:
        rules['zeroSwitch']=int(zero[1])
    return rules


def script(plugin,rules=None):
    import json
    bridge = plugin.read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(bridge).hexdigest() != BRIDGE_SHA:
        raise ValueError('נדרשת גרסה מאומתת של גשר המשחק 1.0.1.')
    planner = (HERE/'planner.js').read_text(encoding='utf-8')
    runner = (HERE/'runner.js').read_text(encoding='utf-8')
    decisions = (HERE/'decisions.js').read_text(encoding='utf-8')
    access = (HERE/'access.js').read_text(encoding='utf-8')
    travel = (HERE/'travel.js').read_text(encoding='utf-8')
    evidence = (HERE/'evidence.js').read_text(encoding='utf-8')
    puzzle = (HERE/'puzzle.js').read_text(encoding='utf-8')
    mission = (HERE/'mission.js').read_text(encoding='utf-8')
    runner = 'const pageRules='+json.dumps(rules or {})+';\n' + evidence + '\n' + puzzle + '\n' + mission + '\n' + travel + '\n' + decisions + '\n' + runner.replace('// ACCESS_MODULE',access)
    return ('(catalog) => {\n' + planner + '\n' + runner +
            '\n;(function(WebSocket){\n' + bridge.decode('utf-8') + '\n})(LocalPipe)\n}')


@contextmanager
def launch(folder, plugin, profiles, headless=False):
    from playwright.sync_api import sync_playwright
    root = game_root(folder)
    source = script(plugin,engine_rules(root))
    # Never preload unseen event pages. The live engine provides the active page.
    maps = {}
    profile = profiles / profile_key(root)
    if (profile.resolve().is_relative_to(root) or profile.resolve().is_relative_to(folder.resolve())
            or root.is_relative_to(profile.resolve()) or profile.is_symlink()
            or profile.resolve()!=profile.absolute()):
        raise ValueError('יש לשמור את הפרופיל מחוץ לתיקיית המשחק.')
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)

    def serve(route):
        req = route.request
        # Use only the pinned bridge inside the isolated browser. Avoid registering
        # a second networked instance in a game with a pre-installed plugin.
        if req.method=='GET' and req.url.startswith(ORIGIN+'/') and unquote(urlsplit(req.url).path).lower()=='/js/plugins/mv_ai_bridge.js':
            return route.fulfill(body='/* Provided in memory */',content_type='application/javascript')
        path = asset(root, req.url)
        if req.method != 'GET' or not path:
            return route.abort('blockedbyclient')
        mime = {'.js':'application/javascript', '.wasm':'application/wasm'}.get(path.suffix)
        route.fulfill(path=path, content_type=mime or mimetypes.guess_type(path)[0] or 'application/octet-stream',
                      headers={'Content-Security-Policy':CSP, 'Cache-Control':'no-store'})

    with sync_playwright() as p:
        browser = {'channel':'chrome'} if os.name == 'nt' else {'executable_path':shutil.which('chromium')}
        ctx = p.chromium.launch_persistent_context(
            profile, **browser, headless=headless, chromium_sandbox=True, no_viewport=not headless,
            service_workers='block', accept_downloads=False, offline=True,
            args=['--autoplay-policy=no-user-gesture-required', '--disable-background-timer-throttling',
                  '--disable-renderer-backgrounding', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
                  '--mute-audio'] if headless else ['--start-maximized', '--autoplay-policy=no-user-gesture-required', '--disable-background-timer-throttling',
                  '--disable-renderer-backgrounding', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
        try:
            ctx.route('**/*', serve)
            ctx.route_web_socket('**/*', lambda ws: ws.close())
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            ctx.on('page', lambda other: other.close() if other != page else None)
            page.on('filechooser', lambda fc: fc.set_files([]))
            page.goto(ORIGIN+'/index.html', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function('window.SceneManager && SceneManager._scene && !!window.PluginManager',
                                   timeout=90000)
            page.evaluate(source,maps)
            del maps
            yield page
        finally:
            ctx.close()


def select_game():
    title = 'בחירת תיקיית משחק RPG Maker מותקן'
    try:
        from tkinter import filedialog
    except ImportError:
        # The Windows embeddable CPython distribution omits Tcl/Tk.
        import ctypes
        from ctypes import wintypes as w
        class BrowseInfo(ctypes.Structure):
            _fields_ = [('owner', w.HWND), ('root', ctypes.c_void_p),
                        ('display', w.LPWSTR), ('title', w.LPCWSTR),
                        ('flags', w.UINT), ('callback', ctypes.c_void_p),
                        ('param', w.LPARAM), ('image', ctypes.c_int)]
        shell = ctypes.windll.shell32
        ole = ctypes.windll.ole32
        initialized = ole.OleInitialize(None) >= 0
        try:
            display = ctypes.create_unicode_buffer(260)
            info = BrowseInfo(display=ctypes.cast(display, w.LPWSTR), title=title, flags=0x41 if initialized else 1)
            shell.SHBrowseForFolderW.restype = ctypes.c_void_p
            item = shell.SHBrowseForFolderW(ctypes.byref(info))
            if not item:
                return ''
            try:
                buf = ctypes.create_unicode_buffer(32768)
                if shell.SHGetPathFromIDListEx(ctypes.c_void_p(item), buf, len(buf), 0):
                    return buf.value
                return ''
            finally:
                ole.CoTaskMemFree(ctypes.c_void_p(item))
        finally:
            if initialized:
                ole.OleUninitialize()
    return filedialog.askdirectory(title=title)


def show_error(message):
    if os.name == 'nt':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, 'Hermes RPG 8', 0x10)
    else:
        from tkinter import messagebox
        messagebox.showerror('Hermes RPG 8', message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('game', type=Path, nargs='?')
    parser.add_argument('--resume', action='store_true',help='Reopen the last selected game')
    parser.add_argument('--plugin', type=Path, default=HERE/'MV_AI_Bridge.js')
    args = parser.parse_args()
    home = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HermesRPG' / 'v8'
    with instance_lock(home) as owner:
        if owner:
            run_game(args, home)


def older_profiles(home):
    for name in {'v8': ('v7', 'v6'), 'v7': ('v6',)}.get(home.name, ()):
        yield home.parent / name


def last_game(home):
    last=home/'last-game.txt'
    try:
        for previous in older_profiles(home):
            if last.exists():
                break
            last=previous/'last-game.txt'
        if not last.exists():
            # Read a legacy location on first use, never its save/profile files.
            last=home.parent/'last-game.txt'
        if not last.is_file() or last.is_symlink() or last.stat().st_size>65536:
            return None
        saved=Path(last.read_text(encoding='utf-8'))
        if saved.is_absolute() and saved.is_dir():
            game_root(saved)
            return saved
    except (OSError, ValueError):
        pass
    return None


@contextmanager
def instance_lock(home):
    # An OS lock releases on a crash. Do not launch two game browsers on a
    # double-click, including when the first process is still in the picker.
    home.mkdir(parents=True,exist_ok=True)
    path=home/'launch.lock'
    if path.resolve()!=path.absolute():
        raise ValueError('Unexpected launcher profile link')
    with path.open('a+b') as guard:
        try:
            if os.name=='nt':
                import msvcrt
                guard.seek(0)
                msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except (BlockingIOError,PermissionError):
            yield False
        else:
            yield True


def profile_key(root):
    return hashlib.sha256(os.fsencode(root)).hexdigest()[:24]


def seed_profile(home, root):
    """One-time copy of one offline game, never the whole browser profile."""
    key = profile_key(root)
    target = home / 'profiles' / key
    if target.exists():
        return
    for previous in older_profiles(home):
        source = previous / 'profiles' / key / 'Default' / 'Local Storage' / 'leveldb'
        if source.is_dir():
            break
    else:
        return
    if source.resolve() != source.absolute() or target.resolve() != target.absolute():
        raise ValueError('Unexpected profile link')
    if target.resolve().is_relative_to(root.resolve()):
        raise ValueError('Profile inside game')
    with instance_lock(previous) as idle:
        if not idle:
            raise BlockingIOError('Close previous version first')
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            stage = Path(temp) / 'profile'
            # MV stores saves in Local Storage. MZ's localforage also needs
            # the origin's IndexedDB slots, not just the checkpoint pointer.
            def copy_db(src, dest, depth=0):
                if depth>6 or src.is_symlink() or src.resolve()!=src.absolute():
                    raise ValueError('Unexpected storage link')
                dest.mkdir(parents=True)
                for file in src.iterdir():
                    if file.name in ('LOCK', 'LOG', 'LOG.old'):
                        continue
                    if file.is_symlink() or file.resolve()!=file.absolute():
                        raise ValueError('Unexpected storage entry')
                    if file.is_dir():
                        copy_db(file,dest/file.name,depth+1)
                    elif file.is_file() and file.stat().st_nlink==1:
                        shutil.copyfile(file,dest/file.name)
                    else:
                        raise ValueError('Unexpected storage entry')

            copy_db(source,stage/'Default'/'Local Storage'/'leveldb')
            for suffix in ('leveldb','blob'):
                relative=Path('IndexedDB')/('https_hermes-rpg.invalid_0.indexeddb.'+suffix)
                storage=source.parents[1]/relative
                if storage.is_dir():
                    copy_db(storage,stage/'Default'/relative)
            stage.rename(target)


def run_game(args, home):
    profiles = home/'profiles'
    last = home/'last-game.txt'
    if args.resume and not args.game:
        args.game=last_game(home)
    if not args.game:
        selected = select_game()
        if not selected:
            return
        args.game = Path(selected)
    try:
        try:
            seed_profile(home, game_root(args.game))
        except BlockingIOError:
            show_error('סגרו את הגרסה הקודמת כדי להעביר עותק של השמירה.')
            return
        with launch(args.game, args.plugin, profiles) as page:
            with tempfile.NamedTemporaryFile(dir=profiles.parent, mode='w', encoding='utf-8',delete=False) as temp:
                temp.write(str(args.game.resolve()))
            os.replace(temp.name,last)
            # Use the regular browser close event. No global hotkeys or desktop input.
            try:
                page.wait_for_event('close', timeout=0)
            except Exception:
                if not page.is_closed():raise
    except Exception:
        show_error('המשחק לא נטען. ודאו ש־Chrome מותקן, שהחלון הקודם סגור ושהמשחק תומך בדפדפן.')
        raise


if __name__ == '__main__':
    main()
