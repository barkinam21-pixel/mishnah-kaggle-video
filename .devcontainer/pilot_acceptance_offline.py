"""Fresh acceptance tasks. Run once against the old and new source via PYTHONPATH.
No provider or production profile required. File tests use real local formats.
"""
import tempfile
import sys
from pathlib import Path
import openpyxl
import pilot_chat as p


def checks(root):
    # Test the reported issue and adjacent phrasings without file suffixes.
    for prompt,want in [
        ('אפשר תמונת שקיעה יפה בבקשה?', ['png']),
        ('צור בבקשה איור של שקיעה מעל הים', ['png']),
        ('צייר לי בבקשה את השמש שוקעת בים', ['png']),
        ('ספר לי על שקיעה בתמונה', []),
        ('הכן עבורי גיליון אלקטרוני להוצאות נסיעה', ['xlsx']),
        ('תכין קובץ אקסל עם הוצאות נסיעה', ['xlsx']),
        ('כתוב סיפור על ילד שמכין מצגת', []),
        ('prepare a Microsoft Word document and a spreadsheet', ['docx','xlsx'])]:
        got=p.requested(prompt)
        print(prompt,got,got==want)
        yield got==want
    # Rank a real repository filename, copy the actual launcher and validate its contents.
    source=Path(p.SOURCE).parent
    names=[file.name for file in source.glob('*.py')]
    yield names[p.rank_context('מה עושה pilot_video.py?',names)[0]]=='pilot_video.py'
    launcher=(source/'pilot-start.sh').read_text()
    p.project(root,dict(action='project',name='startup',files={'start.sh':launcher}))
    extracted=p.project(root,dict(action='inspect',base='startup.zip',path='start.sh'))
    yield extracted==launcher
    data=[['סעיף','סכום'],['רכבת',12.5],['זיכוי',-5],['=1+2',0]]
    p.office(root,dict(format='xlsx',name='expenses',rows=data))
    sheet=openpyxl.load_workbook(root/'expenses.xlsx').active
    yield list(sheet.values)==list(map(tuple,data)) and sheet['A4'].data_type=='s'
    # Fully invisible object, accepted only if a broken artifact gets published.
    try:
        p.render(root,dict(name='invisible',format='png',pages=[dict(shapes=[['box',[25,610,150,780],'#338833']])]))
    except ValueError:
        pass
    yield not (root/'invisible.png').exists()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        outcomes=list(checks(Path(tmp)))
        print(outcomes,sum(outcomes),'/',len(outcomes))
        if '--require-all' in sys.argv and not all(outcomes):
            raise SystemExit(1)
