import json,tempfile
from pathlib import Path
from unittest.mock import patch
import pilot_chat as p
with tempfile.TemporaryDirectory() as d,patch.object(Path,'cwd',return_value=Path(d)),patch.object(p,'phase'):
    root=Path(d)
    for n in range(5):(root/f'{n}.txt').write_text(('data '+str(n)+' ')*1100)
    class Client:
        size=[]
        def run_conversation(self,guide,conversation_history):
            self.size.append(len(guide)+sum(len(m['content']) for m in conversation_history))
            idx=len(self.size)-1
            return {'final_response':json.dumps(dict(action='read',name=f'{idx}.txt')) if idx<5 else 'done'}
    a=Client()
    print(p.execute_request(dict(prompt='inspect project with five logs',history=[],notes=[],job=1),a))
    print(a.size,sum(a.size))
