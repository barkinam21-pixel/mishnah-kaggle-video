import io, tempfile, unittest, wave
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageStat
import pilot_chat as p

class Art(unittest.TestCase):
    def test_sunset(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path,'cwd',return_value=Path(tmp)),patch.object(p,'phase'):
            prompt='צור לי תמונה יפה ופשוטה של שקיעה'
            state,text=p.execute_request(dict(job=1,prompt=prompt,notes=[],history=[]),None)
            self.assertEqual(state,'done')
            self.assertIn('שקיעה',text)
            self.assertNotIn('זריחה',text)
            self.assertIn('בקוד',text)
            image,=Path(tmp).glob('*.png')
            with Image.open(image) as im:
                self.assertGreaterEqual(im.width,1280)
                self.assertGreater(min(ImageStat.Stat(im).stddev),20)
    def test_intent(self):
        for q in ('תמונה של שקיעה יפה ופשוטה','תכין לי תמונת שקיעה','make a beautiful sunset image'):
            self.assertTrue(p.coastal_sunset(q),q)
        for q in ('אל תיצור תמונת שקיעה','כתוב סיפור על תמונת שקיעה','צור תמונת שקיעה במדבר','create sunrise and sunset','make sunset photo','make a sunset image without water','/research sunset'):
            self.assertFalse(p.coastal_sunset(q),q)
    def test_bad_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for page in ({},{'shapes':[['box',[0,580,340,630],'#ffffff']]},{'shapes':[['oval',[40,40,42,42],'#ff5500']]}):
                with self.assertRaises(ValueError):p.render(root,dict(name='bad',format='png',pages=[page]))
            for fmt in ('pdf','gif','mp4'):
                with self.assertRaises(ValueError):p.render(root,dict(name='bad',format=fmt,pages=[{'text':' '}]))
            self.assertEqual(p.files(root),[])
    def test_blank_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):p.publish_project(Path(tmp),'demo',{'main.py':'   '})

    def test_uncredentialed_worker(self):
        import os, subprocess, sys, json, uuid
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            root=home/'.agent-cloud-pilot-v11'/'hermes-lab-ad71824'
            chat=str(uuid.uuid4())
            work=root/'pilot-work'/chat
            work.mkdir(parents=True)
            with patch.object(p,'DB',root/'pilot-chat.sqlite'),p.db() as c:
                c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
                c.execute('create table pilot_phase(job integer primary key,label)')
                c.execute("insert into jobs values(1,?,'',null,'running')",(chat,))
                p.init_recovery(c)
            result=subprocess.run([sys.executable,str(p.SOURCE),'worker','local-art'],
                input=json.dumps(dict(job=1,prompt='תכין לי תמונת שקיעה',history=[],notes=[])),
                env=dict(HOME=d,PATH=os.environ['PATH']),text=True,cwd=work,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('sunset.png',result.stdout)
            with Image.open(work/'sunset.png') as im:im.verify()

    def test_reject_dc_audio(self):
        out=io.BytesIO()
        with wave.open(out,'wb') as audio:
            audio.setparams((1,2,16000,0,'NONE','NONE'))
            audio.writeframes(b'\x02\x00'*4000)
        with self.assertRaises(ValueError):p.media_tools().check_encoded('wav',out.getvalue(),1)
