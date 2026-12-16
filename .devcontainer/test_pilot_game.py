import unittest
import pilot_game as g

class Game(unittest.TestCase):
    def test_menu(self):
        story='''label start:
    menu:
        "To town":
            jump town
        "Wait":
            jump start
label town:
    menu:
        "Library":
            jump archive
label archive:
    "You have arrived."
    return
'''
        self.assertEqual(g.plan(story,'rpy','archive'),['To town','Library'])
        with self.assertRaises(ValueError):g.plan(story.replace('jump town','call town'),'rpy','archive')
    def test_html(self):
        text='<section id="start"><a href="#start">Wait</a><a href="#cafe">בית קפה</a></section><section id="cafe">הגעת</section>'
        self.assertEqual(g.plan(text,'html','cafe'),['בית קפה'])
        with self.assertRaises(ValueError):g.plan(text.replace('#cafe','https://example.org/'),'html','cafe')
        with self.assertRaises(ValueError):g.plan('<script>go()</script>'+text,'html','cafe')
    def test_cycle(self):
        with self.assertRaises(ValueError):g.plan('label start:\n    jump start\nlabel exit:\n    return','rpy','exit')

    def test_upload_and_queue(self):
        import tempfile, uuid
        from pathlib import Path
        from unittest.mock import patch
        import pilot_chat as p
        with tempfile.TemporaryDirectory() as tmp, patch.object(p,'DB',Path(tmp)/'empty.db'),patch.object(p,'W',Path(tmp)):
            chat=str(uuid.uuid4())
            name=p.attach(Path(tmp)/chat,'story.rpy','label start:\n    jump finale\nlabel finale:\n    return')
            with p.db() as c:
                c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
                c.execute("insert into jobs values(1,?,?,NULL,'queued')",(chat,'/play '+name+' finale'))
            with patch.object(p,'run_worker',side_effect=AssertionError):p.work(1)
            with p.db() as c:
                state,reply=c.execute('select state,reply from jobs').fetchone()
                self.assertEqual(state,'done')
                self.assertIn('1. → finale',reply)
