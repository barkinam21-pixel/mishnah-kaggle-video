"""Shortest route through a small static choice graph. No script execution or external links."""
from collections import deque
from html.parser import HTMLParser
import re

ID = r'[A-Za-z_][A-Za-z_0-9]{0,63}'


def add_node(graph, name):
    if not re.fullmatch(ID, name) or name in graph or len(graph) >= 256:
        raise ValueError('node')
    graph[name] = []
    return name


class Sections(HTMLParser):
    """One section per scene. Choices are plain in-page anchors."""
    def __init__(self):
        super().__init__()
        self.graph = {}
        self.node = self.target = None

    def handle_starttag(self, tag, attrs):
        if tag in ('html','body','main','p','h1','h2','br') and not attrs and not self.target:
            return
        if tag=='section' and not self.node and len(attrs)==1 and attrs[0][0]=='id':
            self.node = add_node(self.graph, attrs[0][1] or '')
        elif tag=='a' and self.node and not self.target and len(attrs)==1 and attrs[0][0]=='href':
            href = attrs[0][1] or ''
            if not re.fullmatch('#'+ID, href):
                raise ValueError('link')
            self.target, self.text = href[1:], ''
        else:
            raise ValueError('unsupported HTML')

    def handle_data(self, data):
        if self.target:
            self.text += data

    def handle_endtag(self, tag):
        if tag=='a' and self.target and self.text.strip():
            self.graph[self.node].append((' '.join(self.text.split()), self.target))
            self.target = None
        elif tag=='section' and self.node and not self.target:
            self.node = None
        elif tag not in ('html','body','main','p','h1','h2','br'):
            raise ValueError('unbalanced HTML')


def renpy(text):
    graph = {}
    state = 'end'
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        label = re.fullmatch(r'label ('+ID+r'):', line)
        if label and state in ('end','more'):
            node = add_node(graph, label[1])
            state = 'scene'
        elif state=='scene' and line=='    menu:':
            state = 'choice'
        elif state=='scene' and line=='    return':
            state = 'end'
        elif state=='scene' and re.fullmatch(r'    "[^"]+"', line):
            continue
        elif state in ('choice','more') and re.fullmatch(r'        "[^"]+":', line):
            title = line.strip()[1:-2]
            state = 'target'
        elif state in ('scene','target') and re.fullmatch(('    ' if state=='scene' else '            ')+'jump '+ID,line):
            target = line.split()[-1]
            graph[node].append((title if state=='target' else '→ '+target,target))
            state = 'more' if state=='target' else 'end'
        else:
            raise ValueError('unsupported RenPy')
    if state not in ('more','end'):
        raise ValueError('unfinished scene')
    return graph


def plan(text, kind, goal):
    if len(text.encode()) > 32000:
        raise ValueError('size')
    if kind=='html':
        parser = Sections()
        parser.feed(text)
        parser.close()
        if parser.node:
            raise ValueError('unfinished section')
        graph = parser.graph
    elif kind=='rpy':
        graph = renpy(text)
    else:
        raise ValueError('format')
    if 'start' not in graph or any(dst not in graph for edges in graph.values() for _,dst in edges):
        raise ValueError('missing node')
    pending = deque([('start',[])])
    seen = {'start'}
    while pending:
        node,path = pending.popleft()
        if node==goal:
            return path
        for title,dst in graph[node]:
            if dst not in seen:
                seen.add(dst)
                pending.append((dst,path+[title]))
    raise ValueError('unreachable')


def route(root, prompt):
    match=re.fullmatch(r'/play ((?:[a-f0-9]{8}-)?input-[\w.-]+\.(rpy|html)\.txt) ('+ID+r')',prompt.strip())
    if not match:
        return 'למסלול מקומי יש לצרף קובץ משחק דרך קבצים ולבחור תכנון מסלול.'
    name,kind,goal = match.groups()
    try:
        path=root/name
        if root.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size>32000:
            raise ValueError('file')
        choices=plan(path.read_text(encoding='utf-8'),kind,goal)
        return ('מסלול סטטי מ־start אל '+goal+' · המשחק לא הופעל.\n'+
                '\n'.join(f'{i}. {title}' for i,title in enumerate(choices,1)))
    except (OSError,ValueError,AssertionError):
        return 'לא נמצא מסלול סטטי מאומת. נתמכים תפריטי jump פשוטים או קישורי HTML פנימיים בין מקטעים, ללא תנאים או סקריפטים.'
