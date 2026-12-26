"""Targeted retrieval from the real SQLite worker, no model or network."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import pilot_chat as p

# Older, precise evidence should beat a recent, similarly worded distraction.
CASES = [
    ('בדוק את שגיאת הקוד בממשק בקובץ app/client.js',
     'בדוק שגיאת קוד בממשק אחר', 'app/client.js בגרסה הקודמת'),
    ('מצא מסמך מחקר בעברית על סוללות בדוח בדיקות battery-17.docx',
     'מסמך מחקר בעברית על סוללות בדוח בדיקות battery-71.docx','battery-17.docx נשמר'),
    ('מה סיכמנו על PR #8', 'סיכמנו על PR #9','PR #8 תוקן'),
    ('מה היה השינוי ב-report.xlsx', 'מה היה השינוי בקובץ אחר','report.xlsx נוספו מחירים'),
    ('בדוק באג בגרסה #13','בדוק באג בגרסה #130','גרסה #13 טופלה'),
    ('Compare src/one.py with src/two.py','Compare src/one.py with src/three.py','src/one.py and src/two.py'),
    ('תקלות בשרת', 'רכבת לעבודה','תקלות שרת'),
    ('הגדרות נגישות', 'סידור מטבח', 'accessible keyboard'),
]

class Recall(unittest.TestCase):
    def test_precise_note(self):
        for query,near,wanted in CASES:
            with self.subTest(query=query):
                self.assertEqual(p.relevant(query,[near,wanted],1),[wanted])

    def test_find_shows_match_not_unrelated_prefix(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,'DB',Path(tmp)/'test.db'):
            with closing(p.db()) as db,db:
                db.execute('CREATE TABLE jobs(id integer primary key,chat,prompt,reply,state)')
                db.execute('CREATE TABLE notes(id integer primary key,note,active)')
                db.execute("insert into jobs values(1,'demo','תיעוד',?,'done')",('דוח '*500+' מסמך fox.docx מציין חוב 185 '+'סוף '*500,))
                db.execute("insert into jobs values(2,'other','fox.docx','פרטי','done')")
                db.execute("insert into jobs values(3,'demo','/find fox.docx',null,'queued')")
            p.work(3)
            with closing(p.db()) as db:
                answer,state=db.execute('select reply,state from jobs where id=3').fetchone()
            self.assertEqual(state,'done')
            self.assertNotIn('פרטי',answer)
            self.assertIn('fox.docx מציין חוב 185',answer)
            self.assertLessEqual(len(answer),700)

    def test_model_context_retains_referenced_passage(self):
        hist=[('היום','א'),('אתמול','ב'),('שלשום','ג'),('נתונים','נתון '*600+'חשבונית june.xlsx שולמה '+'המשך '*600)]
        subset=p.remember_context('מתי שילמנו על פי june.xlsx?',hist)
        self.assertEqual(subset[:3],hist[:3])
        prompt=p.compact_dialogue(subset)
        self.assertIn('june.xlsx שולמה',' '.join(r['content'] for r in prompt))
        self.assertLessEqual(sum(len(r['content']) for r in prompt),7600)

    def test_budget_keeps_older_evidence_after_long_turns(self):
        recent=[('בקשה '*460,'תשובה '*580)]*3
        other=[('בדוח בכונן','סיכום '*900+'2026.xlsx שולם אתמול '+'נושא '*600)]
        query='מה כתוב בדוח 2026.xlsx'
        for budget in (3800,7600):
            context=p.compact_dialogue(p.remember_context(query,recent+other),budget)
            self.assertLessEqual(sum(len(r['content']) for r in context),budget)
            self.assertIn('2026.xlsx שולם אתמול',' '.join(r['content'] for r in context))

    def test_no_false_exact_numeric_or_substring(self):
        for query,items in [('#8',['#80','8','18']),('sheet.py',['spreadsheet.py','sheet.pyc'])]:
            self.assertEqual(p.rank_context(query,items),[])

    def test_followup_chain_uses_last_request_until_a_new_topic(self):
        history=[('כן','ok'),('תמשיך בבקשה','ok'),('תשפר','ok'),
                 ('תכנן את השינוי בקובץ client.ts עבור #35','ok'),('בדוק ישן old.py','ok')]
        for q in ('תמשיך כפרה','continue'):
            query=p.focus_query(q,history)
            self.assertIn('client.ts',query)
            self.assertIn('#35',query)
            self.assertNotIn('old.py',query)
        for q in ('תשפר את התיקון בקובץ other.py','מה מזג האוויר','/research abc','תמשיך עם #77'):
            self.assertEqual(p.focus_query(q,history),q)
        self.assertNotIn('client.ts',p.focus_query('תמשיך',[('תקן את המחשב הנייד שלי','ok')]+history))
        self.assertNotIn('client.ts',p.focus_query('תמשיך',[('/review sample','ok')]+history))
        self.assertNotIn('client.ts',p.focus_query('תמשיך',[('תמשיך','ok')]*10+history))

    def test_comparison_covers_both_files_under_pressure(self):
        recent=[('בקשה '*460,'תשובה '*580)]*3
        q='השווה את העלות בין first.xlsx לבין second.xlsx'
        hist=recent+[('עלות','first.xlsx עלות 42'),('עלות','first.xlsx תיאור העלות'),('נתונים','עמוד '*2000+'second.xlsx 65')]
        for budget in (3800,7600):
            context=p.compact_dialogue(p.remember_context(q,hist),budget,p.references(p.terms(q)))
            body=' '.join(m['content'] for m in context)
            self.assertIn('first.xlsx עלות 42',body)
            self.assertIn('second.xlsx 65',body)
            self.assertLessEqual(sum(len(m['content']) for m in context),budget)

    def test_distant_evidence_within_one_turn(self):
        q='השווה #47 ל #12'
        body='נתון '*1600+'#47 נפתח '+('ישן '*1700)+'#47 דחוי '+('ישן '*1600)+'#12 נפתר '+('ישן '*800)
        clipped=p.passage(body,{'#47','#12'},700)
        self.assertIn('#47 נפתח',clipped)
        self.assertIn('#12 נפתר',clipped)
        self.assertLessEqual(len(clipped),700)
        recent=[('בקשה '*460,'תשובה '*580)]*3
        ctx=p.compact_dialogue(p.remember_context(q,recent+[('תקלות',body)]),3800,p.references(p.terms(q)))
        actual=' '.join(m['content'] for m in ctx)
        self.assertIn('#47 נפתח',actual)
        self.assertIn('#12 נפתר',actual)

if __name__=='__main__':unittest.main()
