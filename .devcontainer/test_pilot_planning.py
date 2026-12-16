import json, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p

class Planning(unittest.TestCase):
    def scenario(self,prompt,ops):
        self.guides=[]
        self.history=[]
        class Agent:
            def run_conversation(_,guide,conversation_history):
                self.guides.append(guide)
                self.history.append(conversation_history)
                item=ops.pop(0)
                return dict(final_response=json.dumps(item) if isinstance(item,dict) else item)
        with tempfile.TemporaryDirectory() as d,patch.object(Path,'cwd',return_value=Path(d)),patch.object(p,'phase'):
            for name in ('red','blue'):(Path(d)/(name+'.txt')).write_text('data-'+name)
            return p.execute_request(dict(job=1,prompt=prompt,notes=['private note'],history=[dict(role='user',content='private content')]),Agent())

    def test_replan(self):
        q='בנה פרויקט פייתון עם דיווח בעברית לשנת 2039'
        result=self.scenario(q,[dict(action='read',name='red.txt',also=dict(action='read',name='blue.txt')),
            dict(action='project',name='pair',files={'main.py':'print(2039)'}),'מוכן'])
        self.assertEqual(result[0],'done')
        self.assertIn('data-red',self.guides[1])
        self.assertIn('data-blue',self.guides[1])
        self.assertIn('2039',str(self.history[2])+self.guides[2])
        self.assertNotIn('data-red',str(self.history[2]))
    def test_pair_does_not_expand_authority(self):
        state,text=self.scenario('inspect project',[dict(action='read',name='red.txt',also=dict(action='write',name='a.py',text='pass')),'ok'])
        self.assertNotIn('a.py',text)
        self.assertIn('Invalid action',self.guides[1])
    def test_research(self):
        barrier=threading.Barrier(2)
        def search(source,query):
            barrier.wait(timeout=1)
            return json.dumps([['paper','https://doi.org/10.10/example']]) if source=='papers' else json.dumps(['test',[],[],['https://en.wikipedia.org/wiki/Cloud']])
        with patch.object(p,'public_lookup',side_effect=search) as lookup:
            state,text=self.scenario('/research compare cloud terminology',[dict(action='search',source='wiki',query='cloud',also=dict(action='search',source='papers',query='cloud')),'summary'])
            self.assertEqual(lookup.call_count,2)
            self.assertEqual(state,'done')
            self.assertIn('doi.org',text)
            self.assertIn('wikipedia.org',text)
            self.assertNotIn('private note',str(self.guides)+str(self.history))
            self.assertNotIn('private content',str(self.guides)+str(self.history))
    def test_unsupported_action_cannot_write(self):
        state,text=self.scenario('explain photosynthesis',[dict(action='write',name='unasked.py',text='print(1)'),'ok'])
        self.assertNotIn('unasked.py',text)

    def test_partial_research_keeps_good_branch_and_caps(self):
        def lookup(source,q):
            if source=='wiki':raise TimeoutError()
            return json.dumps([['paper','https://doi.org/10.10/example']])
        pair=lambda q:dict(action='search',source='wiki',query=q,also=dict(action='search',source='papers',query=q))
        with patch.object(p,'public_lookup',side_effect=lookup) as search:
            state,text=self.scenario('/research rainfall',[pair('rain'),pair('rainfall'),pair('rainy')])
            self.assertEqual(state,'paused')
            self.assertEqual(search.call_count,4)
            self.assertIn('doi.org',text)
            self.assertIn('Read failed',self.guides[1])
