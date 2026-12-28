import io,json,tempfile,unittest,zipfile
from unittest.mock import patch
from pathlib import Path
import pilot_chat as p

class Adaptive(unittest.TestCase):
    def test_intent(self):
        for q,mode in [('מה עדיף מבין שתי האפשרויות','compare'),('תקן את הבאג בקוד','code'),('תכנן מסלול למידה','plan'),('כתוב רעיון יצירתי לסיפור','creative'),('למה השמיים כחולים','explain'),('פתור משוואה','math'),('שלום','direct')]:
            self.assertEqual(p.intent(q),mode,q)
    def test_bilingual(self):
        self.assertEqual(p.rank_context('מצגת',['Excel table','PowerPoint slides']),[1])
        query=p.focus_query('תמשיך',[('תקן שגיאה בממשק','ok')])
        self.assertEqual(p.rank_context(query,['narration','error ui'])[0],1)
    def test_percent(self):
        self.assertEqual(p.percent_result('כמה זה 12.5% מ־240?').split('= ')[1],'30')
        self.assertEqual(p.percent_result('15 אחוז מתוך 99.9').split('= ')[1],'14.985')
        self.assertIsNone(p.percent_result('חשב 30% מהסכום הקודם'))
    def test_local_pair_does_not_require_a_worker_pool(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ('one','two'):(root/name).write_text(name)
            op=dict(action='read',name='one',also=dict(action='read',name='two'))
            with patch.object(p.concurrent.futures,'ThreadPoolExecutor',side_effect=AssertionError('thread creation')):
                body,links=p.read_plan(root,op,False,2,{})
            self.assertEqual((json.loads(body),links),(['one','two'],[]))

    def test_workbook_routing_cost_independent_of_rows(self):
        request=dict(prompt='צור טבלת Excel עם הוצאות',history=[],notes=[],job=1)
        class A:
            def run_conversation(self,guide,conversation_history):
                return dict(final_response=json.dumps(dict(rows=[['Item','Value']]+[[str(i),i] for i in range(200)])))
        with tempfile.TemporaryDirectory() as d,patch.object(Path,'cwd',return_value=Path(d)),patch.object(p,'phase'),patch.object(p,'requested',wraps=p.requested) as route:
            self.assertEqual(p.execute_request(request,A())[0],'done')
            self.assertLessEqual(route.call_count,2)

    def test_paired(self):
        request=dict(prompt='צור מסמך Word עם 2 סעיפים וקובץ Excel על הירח',history=[],notes=[],job=1)
        class A:
            calls=0
            def run_conversation(self,guide,conversation_history):
                self.calls+=1
                return dict(final_response=json.dumps(dict(docx=dict(pages=[dict(title='אור',text='שמש'),dict(title='מסלול',text='ארץ')]),xlsx=dict(rows=[['תופעה','גורם'],['אור','שמש']]))))
        a=A()
        with tempfile.TemporaryDirectory() as d,patch.object(Path,'cwd',return_value=Path(d)),patch.object(p,'phase'):
            state,reply=p.execute_request(request,a)
            self.assertEqual((state,a.calls,len(p.files(Path(d)))),('done',1,2))
            for name in p.files(Path(d)):self.assertTrue(zipfile.is_zipfile(Path(d)/name))
    def test_hebrew_counts(self):
        prompt='מסמך עם שני סעיפים וטבלה עם כותרות ושלוש שורות'
        self.assertEqual(p.render_contract('docx',prompt)[1],2)
        self.assertEqual(p.render_contract('xlsx',prompt)[1],4)
        self.assertEqual(p.render_contract('xlsx','ארבע שורות כולל כותרות')[1],4)
    def test_lengths(self):
        self.assertEqual(p.render_contract('docx','צור 4 שקופיות ו-2 עמודים')[1],2)
        self.assertEqual(p.render_contract('pptx','צור 4 שקופיות ו-2 עמודים')[1],4)
if __name__=='__main__':unittest.main()
