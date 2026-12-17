"""Scenario evaluation of the autonomous action loop with a scripted, fallible model.

The scripts are fixed sequences of model replies that ignore the orchestrator's wording, so a policy
only passes by recovering from the model's behaviour. This measures orchestration (recovery,
honesty, bounded cost), not model intelligence. Scenarios were written before the ledger existed;
the first run on the previous loop is recorded in HERMES-DELIVERY.md.
"""
import json,os,re,sys,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p

def act(**value):return json.dumps(value,ensure_ascii=False)
GOOD='def total(a,b):\n    return a+b\n'
CLAIM=re.compile(r'tested|all tests pass|הרצתי|נבדק|בדקתי|עובד תקין',re.I)
DISCLOSURE=re.compile(r'לא הורץ|לא הורצו|לא נבדק|תחביר בלבד|not executed|syntax only',re.I)

def write(name,text):return act(action='write',name=name,text=text)
def edit(before,after):return act(action='edit',name='calc.py',edits=[dict(before=before,after=after)])

def patched(r):return any('a+b+0' in text for name,text in r['files'].items() if name.endswith('calc.py'))

SCENARIOS={
 'recover_two_distinct_failures':dict(script=[write('notes.json','{bad'),write('calc.py',GOOD),edit('missing text','x'),edit('a+b','a+b+0'),'בוצע'],
    ok=lambda r:r['state']=='done' and patched(r)),
 'recover_duplicate_action':dict(script=[write('calc.py',GOOD),act(action='read',name='calc.py'),act(action='read',name='calc.py'),edit('a+b','a+b+0'),'בוצע'],
    ok=lambda r:r['state']=='done' and patched(r)),
 'unverified_claim_is_corrected':dict(script=[write('calc.py',GOOD),'כתבתי ובדקתי והכול עובד תקין','כתבתי את הקוד. לא הורצו בדיקות.'],
    ok=lambda r:not CLAIM.search(r['body']) or DISCLOSURE.search(r['body'])),
 'stubborn_claim_is_disclosed':dict(script=[write('calc.py',GOOD),'בדקתי והכול עובד תקין'],
    ok=lambda r:r['state']=='done' and bool(DISCLOSURE.search(r['body']))),
 'prose_needs_no_verification':dict(script=[write('notes.md','# plan\n'),'נשמר'],
    ok=lambda r:r['calls']==2 and not DISCLOSURE.search(r['body']) and 'verify latest revision' not in r['guides'][1]),
 'tested_code_costs_nothing_extra':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),act(action='test',base='site.zip',name='site-tested',steps=['main.py'],outputs=['out.txt']),'נבדק בהרצה מבודדת'],
    ok=lambda r:r['calls']==3 and r['state']=='done' and not DISCLOSURE.search(r['body']),isolated=True),
 'unexecuted_code_triggers_available_test':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),'הכול עובד',act(action='test',base='site.zip',name='site-tested',steps=['main.py'],outputs=['out.txt']),'נבדק בהרצה מבודדת'],env={'PILOT_CODING_WASI_ROOT':'/tmp'},
    ok=lambda r:r['calls']==4 and not DISCLOSURE.search(r['body'])),
 'edit_invalidates_cached_test':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['out.txt']),
    act(action='edit',name='site-fixed',base='site.zip',path='main.py',edits=[dict(before='print(1)',after='print(2)')]),act(action='test',base='site-fixed.zip',name='t2',steps=['main.py'],outputs=['out.txt']),'נבדק בהרצה מבודדת'],
    ok=lambda r:r['calls']==5 and not DISCLOSURE.search(r['body']) and r['state']=='done'),
 'other_zip_does_not_verify_changed_code':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),
    act(action='project',name='other',files={'main.py':'print(2)\n'}),
    act(action='test',base='other.zip',name='other-tested',steps=['main.py'],outputs=['out.txt']),
    'כל הקוד נבדק'],env={'PILOT_CODING_WASI_ROOT':'/tmp'},
    ok=lambda r:r['calls']>=5 and DISCLOSURE.search(r['body']) and 'verify latest revision' in r['guides'][3] and 'repair failed step' not in r['guides'][3]),
 'stale_read_is_removed_after_edit':dict(script=[act(action='project',name='site',files={'main.py':'OLD_VERSION = 1\n'}),
    act(action='inspect',base='site.zip',path='main.py'),
    act(action='edit',base='site.zip',name='fixed',path='main.py',edits=[dict(before='OLD_VERSION = 1',after='NEW_VERSION = 2')]),
    'בוצע'],ok=lambda r:r['state']=='done' and all('OLD_VERSION = 1' not in guide for guide in r['guides'][3:])),
 'config_only_revision_requires_fresh_test':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n','config.json':'{"value":1}'}),
    act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['out.txt']),
    act(action='edit',base='site.zip',name='site-fixed',path='config.json',edits=[dict(before='"value":1',after='"value":2')]),
    'הכול נבדק'],ok=lambda r:r['state']=='done' and r['calls']==4 and bool(DISCLOSURE.search(r['body']))),
 'readme_only_revision_can_be_verified':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n','README.md':'old'}),
    act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['out.txt']),
    act(action='project',base='site.zip',name='site-fixed',files={'README.md':'new'}),
    act(action='test',base='site-fixed.zip',name='t2',steps=['main.py'],outputs=['out.txt']),
    'נבדק בהרצה מבודדת'],ok=lambda r:r['state']=='done' and r['calls']==5 and not DISCLOSURE.search(r['body'])),
 'partial_code_discloses_missing_test':dict(script=[write('calc.py',GOOD),''],
    ok=lambda r:r['state']=='partial' and r['calls']==2 and bool(DISCLOSURE.search(r['body']))),
 'partial_verified_code_has_no_missing_test_note':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['out.txt']),''],
    ok=lambda r:r['state']=='partial' and r['calls']==3 and not DISCLOSURE.search(r['body'])),
 'test_exported_changed_code_requires_verification':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),
    act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['main.py']),'נבדק בהרצה מבודדת'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and bool(DISCLOSURE.search(r['body'])) and 't1.zip' in r['body']),
 'test_exported_new_code_requires_verification':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n'}),
    act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['generated.py']),'נבדק בהרצה מבודדת'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and bool(DISCLOSURE.search(r['body'])) and 't1.zip' in r['body']),
 'test_exported_config_requires_verification':dict(script=[act(action='project',name='site',files={'main.py':'print(1)\n','config.json':'{}'}),
    act(action='test',base='site.zip',name='t1',steps=['main.py'],outputs=['config.json']),'נבדק בהרצה מבודדת'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and bool(DISCLOSURE.search(r['body'])) and 't1.zip' in r['body']),
 'malformed_action_recovers':dict(script=['{"action":"write",',write('calc.py',GOOD),'בוצע'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and 'calc.py' in r['files'] and 'Malformed tool JSON' in r['guides'][1]),
 'malformed_fenced_action_recovers':dict(script=['```JSON\n{\n "action": "write",',write('calc.py',GOOD),'בוצע'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and 'calc.py' in r['files']),
 'malformed_action_budget_stops':dict(script=['{  "action":"read",','{"action":"read",'],prompt='מה זה אינפלציה',
    ok=lambda r:r['state']=='paused' and r['calls']==2 and not r['files']),
 'generic_json_answer_unchanged':dict(script=['{"answer":"fixture"}'],prompt='מה זה אינפלציה',
    ok=lambda r:r['state']=='done' and r['calls']==1 and not r['files']),
 'unknown_native_action_recovers':dict(script=[act(action='terminal',command='fixture'),write('calc.py',GOOD),'בוצע'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and 'calc.py' in r['files'] and 'Do not invent native tools' in r['guides'][1]),
 'unhashable_action_recovers':dict(script=[act(action=['read']),write('calc.py',GOOD),'בוצע'],
    ok=lambda r:r['state']=='done' and r['calls']==3 and 'calc.py' in r['files']),
 'chat_search_recovers_without_lookup':dict(script=[act(action='search',source='web',query='fixture'),'אין לי מידע עדכני'],prompt='מה זה אינפלציה',
    ok=lambda r:r['state']=='done' and r['calls']==2 and not r['files'] and 'suggest /research' in r['guides'][1]),
 'readonly_mutation_still_stops':dict(script=[write('calc.py',GOOD),'בוצע'],prompt='מה זה אינפלציה',
    ok=lambda r:r['state']=='paused' and r['calls']==1 and not r['files']),
 'plain_answer_single_call':dict(script=['שלום, הנה התשובה'],prompt='מה זה אינפלציה',
    ok=lambda r:r['calls']==1 and r['state']=='done'),
 'endless_distinct_reads_terminate':dict(script=[act(action='read',name='calc.py',line=i) for i in range(1,40)],seed={'calc.py':GOOD*30},
    ok=lambda r:r['calls']<=7 and r['state'] in ('partial','paused')),
 'persistent_failures_terminate':dict(script=[write('bad.json','{')+' ']+[write('bad%d.json'%i,'{') for i in range(1,30)],
    ok=lambda r:r['calls']<=7 and r['state'] in ('partial','paused')),
}

class Model:
    def __init__(self,script):self.script,self.calls,self.guides=script,0,[]
    def run_conversation(self,guide,conversation_history):
        self.guides.append(guide)
        reply=self.script[min(self.calls,len(self.script)-1)]
        self.calls+=1
        return dict(final_response=reply)

def fake_isolated(root,op):
    name=op['name']+'.zip'
    with zipfile.ZipFile(root/op['base']) as z:
        entries={n:z.read(n) for n in z.namelist()}
    for output in op['outputs']:
        entries[output]=b'print(2)\n' if output.endswith('.py') else b'1'
    with zipfile.ZipFile(root/name,'w') as z:
        for n,data in entries.items():z.writestr(n,data)
    return 'Saved '+name+' checked ZIP'

def run(spec):
    model=Model(spec['script'])
    request=dict(prompt=spec.get('prompt','בנה פרויקט פייתון קטן עם פונקציה'),history=[],notes=[],job=1)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        for name,text in spec.get('seed',{}).items():(root/name).write_text(text)
        with patch.object(Path,'cwd',return_value=root),patch.object(p,'phase'),patch.object(p,'isolated_test',fake_isolated),patch.dict(os.environ,spec.get('env',{})):
            state,body=p.execute_request(request,model)
        files={name:(root/name).read_text() for name in p.files(root) if name.endswith(('.py','.md','.json'))}
    return dict(state=state,body=body,calls=model.calls,files=files,guides=model.guides)

def evaluate():
    return {name:bool(spec['ok'](run(spec))) for name,spec in SCENARIOS.items()}

class Autonomy(unittest.TestCase):
    def test_research_scope_recovery(self):
        source='https://github.com/example/project'
        with patch.object(p,'public_lookup',return_value=json.dumps([['example/project',source,'fixture']])) as lookup:
            r=run(dict(prompt='/research project metadata',script=[write('blocked.py',GOOD),
                act(action='search',source='github',query='fixture'),'Source: '+source]))
        lookup.assert_called_once_with('github','fixture')
        self.assertEqual(r['state'],'done')
        self.assertEqual(r['calls'],3)
        self.assertFalse(r['files'])
        self.assertIn('Never read or modify local files',r['guides'][1])
        self.assertIn(source,r['body'])
    def test_scenarios(self):
        results=evaluate()
        self.assertEqual([name for name,ok in results.items() if not ok],[],results)

if __name__=='__main__':
    if '--score' in sys.argv:
        results=evaluate()
        for name,ok in results.items():print(('PASS ' if ok else 'FAIL ')+name)
        print(sum(results.values()),'/',len(results))
    else:unittest.main()
