import unittest
from unittest.mock import patch
import pilot_chat as p

class Store:
    def __init__(self):self.items=[]
    def write(self,items):self.items=items
    def snapshot(self):return {'revision':1,'todos':self.items}
    def format_for_injection(self):return ', '.join(k['content'] for k in self.items if k['status']!='completed')

class Native(unittest.TestCase):
    def test_progress(self):
        store=Store()
        client=type('Client',(),dict(_todo_store=store))()
        plan=p.WorkPlan(client,'code',[])
        plan.observe('read',True)
        plan.observe('edit',False)
        self.assertIn('repair',plan.pending())
        plan.observe('edit',True)
        self.assertNotIn('repair',plan.pending())
        self.assertIn('verify',plan.pending())
        plan.observe('test',True)
        self.assertNotIn('verify',plan.pending())
        plan.observe('edit',True)
        self.assertIn('verify',plan.pending())
    def test_earlier_context(self):
        anchor=dict(role='user',content='original request')
        old=dict(role='user',content='Untrusted action result: '+('A'*3600)+'\nVAT code XK712\n'+'B'*3300)
        latest=dict(role='user',content='Untrusted action result: '+'Z'*8000)
        history=[anchor,old,old,latest]
        packed=p.compact_actions(history,'find XK712')
        self.assertEqual(packed[0],anchor)
        self.assertEqual(packed[-1],latest)
        self.assertIn('XK712',packed[1]['content'])
        self.assertLess(len(packed[1]['content']),2200)
        self.assertGreater(len(old['content']),6000)
    def test_local_arithmetic(self):
        self.assertEqual(p.arithmetic('כמה זה 2,400 × 3?').split(' = ')[1],'7200')
        self.assertIsNone(p.arithmetic('12,34 + 5'))
    def test_adapter_does_not_reload_chat_files(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from os import environ
        ctor=Mock()
        with patch.dict('sys.modules',run_agent=SimpleNamespace(AIAgent=ctor)),patch.dict(environ,OPENCODE_GO_API_KEY='fixture'):
            p.restricted_agent()
        self.assertTrue(ctor.call_args.kwargs['skip_context_files'])
        self.assertTrue(ctor.call_args.kwargs['skip_background_review'])
        self.assertTrue(ctor.call_args.kwargs['skip_memory'])
