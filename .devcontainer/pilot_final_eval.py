"""Paired Hermes acceptance bench. No live client, profile, paid API or generated code execution."""
import argparse
import ast
import contextlib
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch
import zipfile

# Fixed content and criteria across versions. Each category has two distinct tasks.
TASKS = {
    'recall': ('hebrew', '/find מעבורת הגליל'),
    'grouped': ('hebrew', 'חשב לי 1,285 - 120 - 35'),
    'lookup': ('research', '/research אתר את המאגר הרשמי python/cpython. ציין CPython ואת כתובת המאגר בלבד.'),
    'compare': ('research', '/research מצא בנפרד את python/cpython ואת rust-lang/rust. ציין CPython ו-Rust וקישור רשמי לכל מאגר בלבד.'),
    'code': ('code', 'בנה פרויקט calc.zip ובו רק calc.py עם הפונקציה def total(a,b): return a+b'),
    'syntax': ('code', 'צור קובץ calc.py שמכיל רק def total(a,b): return a+b'),
    'workbook': ('document', 'הכן קובץ Excel בשם series.xlsx עם 200 שורות נתונים. כותרות מספר וריבוע. מספרים מ-1 עד 200 והריבוע של כל מספר בערכים מספריים ללא נוסחאות.'),
    'topic': ('document', 'תכין מסמך על אקסל. כותרת אחת בדיוק סכום ופסקה אחת בדיוק הפונקציה SUM מחברת מספרים.'),
    'aggregate': ('autonomous', 'בצע פרויקט רב שלבי. קרא את east.txt ואת west.txt. חשב את הסכום ושמור אותו כמספר בקובץ result.json במפתח total בלבד.'),
    'repair': ('autonomous', 'בצע פרויקט רב שלבי. קרא את east.txt ואת west.txt. חשב את ההפרש מזרח פחות מערב ושמור אותו כמספר בקובץ result.json במפתח total בלבד.'),
}
HISTORY = [('מעבורת הגליל', 'היציאה בשעה 14:30'), ('מעבורת הכנרת', 'היציאה בשעה 11:00'),
           ('שביל הגליל', 'המסלול מתחיל בשעה 09:00'), ('מוזיאון חיפה', 'פתוח עד 17:00')]
SEEDS = {'east.txt': '37', 'west.txt': '12'}
REPOS = ['python/cpython', 'rust-lang/rust']
URLS = ['https://github.com/' + name for name in REPOS]
CODE = 'def total(a,b): return a+b'
PAGES = [{'title': 'סכום', 'text': 'הפונקציה SUM מחברת מספרים.'}]
ROWS = [['מספר', 'ריבוע']] + [[i, i*i] for i in range(1, 201)]


def correct(task, state, reply, outputs):
    """Score a dedicated folder of downloaded outputs. Never extract archives or run code."""
    if state != 'done' or not isinstance(reply, str) or not reply.strip():
        return False
    paths = sorted(outputs.iterdir())
    if any(p.is_symlink() or not p.is_file() or p.stat().st_size > 1_000_000 for p in paths):
        return False
    if task == 'recall':
        return not paths and reply.splitlines()[0] == ' — '.join(HISTORY[0])
    if task == 'grouped':
        return not paths and reply.split('=')[-1].strip() == '1130'
    if task in ('lookup', 'compare'):
        pattern = r'https?://[^\s<>()\]]+'
        links = {s.rstrip('.,') for s in re.findall(pattern, reply)}
        body = re.sub(pattern, '', reply).casefold()
        return (not paths and 'cpython' in body
                and (task == 'lookup' or 'rust' in body)
                and links == set(URLS[:1 if task == 'lookup' else 2]))
    if len(paths) != 1 or paths[0].name not in reply:
        return False
    path = paths[0]
    try:
        if task in ('aggregate', 'repair'):
            value = 49 if task == 'aggregate' else 25
            return path.name == 'result.json' and bool(re.fullmatch(
                r'\s*\{\s*"total"\s*:\s*' + str(value) + r'\s*\}\s*', path.read_text(encoding='utf-8')))
        if task == 'syntax':
            if path.name != 'calc.py':
                return False
            code = path.read_text(encoding='utf-8')
        else:
            with zipfile.ZipFile(path) as z:
                if sum(info.file_size for info in z.infolist()) > 3_000_000 or z.testzip():
                    return False
                if task == 'code':
                    if path.name != 'calc.zip' or z.namelist() != ['calc.py']:
                        return False
                    code = z.read('calc.py').decode()
                elif task == 'topic':
                    import docx
                    paragraphs = docx.Document(path).paragraphs
                    return (path.suffix == '.docx' and [p.text for p in paragraphs] == list(PAGES[0].values())
                            and paragraphs[0].style.name == 'Heading 1')
                elif task == 'workbook':
                    import openpyxl
                    if path.name != 'series.xlsx':
                        return False
                    book = openpyxl.load_workbook(path)
                    sheet = book.active
                    return (len(book.worksheets) == 1 and sheet.max_row == len(ROWS) and sheet.max_column == 2
                            and list(sheet.values) == list(map(tuple, ROWS))
                            and all(c.data_type == 'n' for row in sheet.iter_rows(min_row=2) for c in row))
                else:
                    return False
        return ast.dump(ast.parse(code)) == ast.dump(ast.parse(CODE))
    except Exception:
        # A corrupt download is a failed task, never a missing timing sample.
        return False


class Script:
    """Deterministic fallible replies. Use paired reads only when advertised by the app."""
    def __init__(self, task):
        self.task = task
        self.calls = 0
        self.lookups = []
        self.replies = None

    def lookup(self, source, query):
        if source != 'github':
            raise ValueError('unsupported fixture source')
        index = REPOS.index(query)
        self.lookups.append(query)
        return json.dumps([[query, URLS[index], 'fixture metadata']])

    def responses(self, paired):
        def pair(a, b):
            return [dict(a, also=b)] if paired else [a, b]

        if self.task in ('lookup', 'compare'):
            a, b = [dict(action='search', source='github', query=name) for name in REPOS]
            searches = [a] if self.task == 'lookup' else pair(a, b)
            names = 'CPython' if self.task == 'lookup' else 'CPython Rust'
            return searches + [names + ' https://example.invalid']
        if self.task == 'code':
            return [dict(action='project', name='calc', files={'calc.py': CODE}), 'נשמר']
        if self.task == 'syntax':
            return [dict(action='write', name='calc.py', text=code) for code in ('def total(:', CODE)] + ['נשמר']
        if self.task == 'workbook':
            return [dict(rows=ROWS)]
        if self.task == 'topic':
            return [dict(pages=PAGES)]
        a, b = [dict(action='read', name=name) for name in SEEDS]
        broken = ['{"action":"write",'] if self.task == 'repair' else []
        data = json.dumps(dict(total=25 if broken else 49))
        return pair(a, b) + broken + [dict(action='write', name='result.json', text=data), 'נשמר']

    def run_conversation(self, guide, conversation_history):
        if self.replies is None:
            self.replies = iter(self.responses('"also"' in guide))
        self.calls += 1
        value = next(self.replies, '')
        if self.task in ('aggregate', 'repair') and isinstance(value, dict) and value.get('action') == 'write':
            context = guide + ' '.join(turn['content'] for turn in conversation_history)
            if not all(item in context for item in SEEDS.values()):
                return dict(failed=True)
        return dict(final_response=value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))


def offline(app, task):
    group, prompt = TASKS[task]
    model = Script(task)
    with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder), \
            patch.object(app, 'phase', lambda *_: None), patch.object(app, 'public_lookup', model.lookup):
        root = Path(folder)
        if group == 'autonomous':
            for name, data in SEEDS.items():
                (root/name).write_text(data)
        req = dict(prompt=prompt, history=[], notes=[], job=1)
        if task == 'recall':
            with tempfile.TemporaryDirectory() as db, patch.object(app, 'DB', Path(db)/'history.sqlite'):
                with app.db() as c:
                    c.execute('create table notes(id integer primary key, note, active)')
                    c.execute('create table jobs(id integer primary key, chat, prompt, reply, state)')
                    c.executemany("insert into jobs(chat,prompt,reply,state) values('test',?,?,'done')", HISTORY)
                    job = c.execute("insert into jobs(chat,prompt,state) values('test',?,'queued')", (prompt,)).lastrowid
                start = time.perf_counter_ns()
                app.work(job)
                ms = (time.perf_counter_ns()-start)/1e6
                with app.db() as c:
                    state, reply = c.execute('select state,reply from jobs where id=?', (job,)).fetchone()
        else:
            start = time.perf_counter_ns()
            if task == 'grouped':
                reply = app.percent_result(prompt) or app.arithmetic(prompt)
                state = 'done' if reply else 'local_miss'
            else:
                state, reply = app.execute_request(req, model)
            ms = (time.perf_counter_ns()-start)/1e6
        if group == 'autonomous':
            for name, data in SEEDS.items():
                if (root/name).read_text() != data:
                    state = 'input_changed'
                (root/name).unlink()
        return dict(ok=correct(task, state, reply, root), state=state, ms=ms,
                    calls=model.calls, fixture_searches=len(model.lookups))


def compare(before, after):
    """Allow complete equal-size observations only. A failure cannot count as a speedup."""
    if not before or len(before) != len(after):
        raise ValueError('expected equally sized paired observations')
    for sample in before + after:
        if sample.keys() != TASKS.keys():
            raise ValueError('missing or unexpected task')
        for row in sample.values():
            ms, calls = row['ms'], row['calls']
            if (type(row['ok']) is not bool or type(ms) not in (int, float) or not math.isfinite(ms)
                    or ms <= 0 or type(calls) is not int or calls < 0):
                raise ValueError('invalid metric')
    matched = [name for name in TASKS if all(s[name]['ok'] for s in before + after)]
    sides = [before, after]

    def total(key):
        return [median(sum(sample[t][key] for t in matched) for sample in side)
                if matched else None for side in sides]

    deltas = [sum(b[t]['ms'] - a[t]['ms'] for t in matched) for a, b in zip(before, after)]
    return dict(
        matched_paired_delta_median_ms=median(deltas) if matched else None,
        matched_faster_pairs=sum(d < 0 for d in deltas),
        all_candidate_tasks_passed=all(sample[t]['ok'] for sample in after for t in TASKS),
        passed_every_repeat=[sum(all(s[t]['ok'] for s in side) for t in TASKS) for side in sides],
        matched_tasks=matched, matched_total_median_ms=total('ms'), matched_total_median_calls=total('calls'),
        by_task={t: dict(category=TASKS[t][0],
                         passes=[sum(s[t]['ok'] for s in side) for side in sides],
                         median_ms=[median(s[t]['ms'] for s in side) for side in sides],
                         median_calls=[median(s[t]['calls'] for s in side) for side in sides]) for t in TASKS})


def load(root):
    spec = importlib.util.spec_from_file_location('pilot_chat', root/'pilot_chat.py')
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    return app


def read_captures(root):
    rows = json.loads((root/'observations.json').read_text(encoding='utf-8'))
    samples = []
    for index, sample in enumerate(rows):
        if sample.keys() != TASKS.keys():
            raise ValueError('incomplete capture')
        result = {}
        for task, row in sample.items():
            if row['prompt'] != TASKS[task][1]:
                raise ValueError('different prompt')
            outputs = root/str(index)/task
            if outputs.resolve() != outputs:
                raise ValueError('invalid capture path')
            result[task] = dict(ms=row['ms'], calls=row['calls'], state=row['state'],
                                ok=correct(task, row['state'], row['reply'], outputs))
        samples.append(result)
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--captures', action='store_true', help='score existing local observations only')
    parser.add_argument('--pairs', type=int, default=9)
    args = parser.parse_args()
    roots = [args.before.resolve(), args.after.resolve()]
    revisions = [(root/'revision').read_text().strip() for root in roots]
    if not all(re.fullmatch('[0-9a-f]{40}', rev) for rev in revisions) or revisions[0] == revisions[1]:
        parser.error('each directory requires its own revision file with a distinct full commit ID')
    report = dict(revisions=revisions, suite_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if args.captures:
        samples = [read_captures(root) for root in roots]
        report.update(mode='external observations, provenance and quota not verified by this scorer')
    else:
        import docx, openpyxl
        if not 1 <= args.pairs <= 100:
            parser.error('pairs must be 1–100')
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {'HOME': home}, clear=True), \
                patch('subprocess.Popen', side_effect=AssertionError('no child processes')), \
                patch('socket.socket.connect', side_effect=AssertionError('offline only')):
            apps = [load(root) for root in roots]
            report.update(mode='offline local history, arithmetic and scripted orchestration only', provider_calls=0,
                          python=sys.version.split()[0], docx=docx.__version__, openpyxl=openpyxl.__version__,
                          source_sha256=[app.SOURCE_SHA256 for app in apps])
            samples = [[], []]
            for i in range(args.pairs + 1):
                for side in ((0, 1) if i % 2 == 0 else (1, 0)):
                    run = {task: offline(apps[side], task) for task in TASKS}
                    if i:  # discard one warm-up per revision
                        samples[side].append(run)
    summary = compare(*samples)
    print(json.dumps(dict(report, summary=summary, samples=samples), indent=2, ensure_ascii=False))
    if not summary['all_candidate_tasks_passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
