"""Deterministic checks for selection, edit safety, repair routing and Office generation."""
from pathlib import Path
from unittest.mock import patch
import contextlib, os, tempfile, json, io, sys
import pilot_chat as app

def selection():
    notes=['one','two','unrelated','ממשק בעברית','Build the dev/backend.py file']
    assert app.relevant('תיקון dev/backend.py',notes,1)==[notes[-1]]
    assert app.relevant('עיצוב הממשק',notes,1)==[notes[-2]]
    assert app.relevant('תקלה בנגן',['מזג אוויר','תקלה ישנה'],1)==['תקלה ישנה']
    history=[('q'*2000,'a'*1998+'OK')]*5
    short=app.compact_dialogue(history)
    assert sum(len(v['content']) for v in short)<=7600
    assert short[-1]['content'].endswith('OK')
    request=dict(prompt='/research books',notes=['private info'],history=[])
    prompt=app.tool_prompt(request,True)
    assert 'private info' not in prompt and 'write' not in prompt
    print('recall, dialogue size, research context passed')

def edits(root):
    app.project(root,dict(action='project',name='sample',files={'a.py':'a=1\nb=2\n','b.py':'print(3)'}))
    spec=dict(action='edit',name='rev',base='sample.zip',path='a.py',edits=[dict(before='b=2',after='b=4')])
    app.project(root,spec)
    read=dict(action='inspect',path='a.py')
    assert app.project(root,dict(read,base='rev.zip',find='b='))=='2: b=4'
    assert app.project(root,dict(read,base='sample.zip',line=2))=='b=2\n'
    assert app.project(root,dict(read,base='rev.zip',path='b.py'))=='print(3)'
    for before,after in [('b=2','return 1'),('=',''),('absent','')]:
        try:app.project(root,dict(spec,name='bad',edits=[dict(before=before,after=after)]))
        except (SyntaxError,ValueError):pass
        else:raise AssertionError('unsafe edit')
    assert not (root/'bad.zip').exists()
    print('precise patch and unchanged original passed')

def repair(root):
    class Fixture:
        def __init__(self):
            self.responses=iter([json.dumps(dict(action='write',name='answer.py',text=t)) for t in ('if :','print(1)')]+['done'])
            self.requests=[]
        def run_conversation(self,guide,conversation_history):
            self.requests.append(guide)
            return dict(final_response=next(self.responses))
    stub=Fixture()
    request=json.dumps(dict(job=4,prompt='write script',history=[],notes=[]))
    out=io.StringIO()
    with patch.object(app,'restricted_agent',return_value=stub),patch.object(app,'phase'),patch.object(sys,'stdin',io.StringIO(request)),contextlib.redirect_stdout(out),contextlib.chdir(root):
        app.agent()
    assert 'line 1' in stub.requests[1] and 'answer.py' in out.getvalue()
    assert (root/'answer.py').read_text()=='print(1)'
    print('simulated invalid source -> diagnostic -> corrected file passed')

def office(root):
    import openpyxl,docx,pptx
    for kind in ('docx','pptx','xlsx'):
        app.render(root,dict(name='demo',format=kind,pages=[dict(title='דוח',text='תוצאות הבדיקה')],rows=[['שם','מספר'],['=1+1',34]]))
    sheet=openpyxl.load_workbook(root/'demo.xlsx').active
    assert sheet['A2'].data_type=='s' and sheet['B2'].value==34
    assert docx.Document(root/'demo.docx').paragraphs[0].text=='דוח'
    assert pptx.Presentation(root/'demo.pptx').slides[0].shapes[1].text=='תוצאות הבדיקה'
    print('DOCX, PPTX, XLSX and literal spreadsheet cells passed')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        selection();edits(root);repair(root);office(root)
