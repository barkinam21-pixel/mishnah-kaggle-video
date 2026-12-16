"""Offline microbenchmarks. Run against either checkout via PYTHONPATH and python -P."""
import os, statistics, sys, tempfile, time, uuid
from pathlib import Path
import pilot_chat as p

def measure(label,fn,n=11):
    times=[]
    for _ in range(n):
        start=time.perf_counter()
        fn()
        times.append(1000*(time.perf_counter()-start))
    print(label,'median ms',round(statistics.median(times),2),'n',n)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        p.DB=root/'bench.db'
        with p.db() as c:
            c.execute('create table jobs(id integer primary key,chat,prompt,reply,state)')
            c.execute("insert into jobs values(1,?,'demo',null,'running')",(str(uuid.uuid4()),))
            p.init_recovery(c)
        hist=[(f'סיכום הוצאות רבעון {i}',('החזר הוצאות נסיעה ורכבת '+str(i))*60) for i in range(80)]
        measure('80 turn recall',lambda:p.remember_context('איפה הכרטיס לרכבת?',hist))
        measure('fresh worker print',lambda:p.run_worker(1,[sys.executable,'-c','print(42)'],'',{'PATH':os.environ['PATH']},root))
