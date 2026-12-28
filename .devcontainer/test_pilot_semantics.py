"""Offline A/B retrieval checks. Fixed examples are regression data, not a model benchmark."""
import math
import re
import unittest
from unittest.mock import patch

import pilot_chat as p


def lexical_baseline(prompt,items):
    keys=set(re.findall(r'[\w]+(?:[./-][\w]+)*',prompt.casefold()))
    scores=[]
    for item in items:
        words=set(re.findall(r'[\w]+(?:[./-][\w]+)*',item.casefold()))
        scores.append(len(keys&words))
    return sorted((i for i,score in enumerate(scores) if score),key=lambda i:(-scores[i],i))


class Semantics(unittest.TestCase):
    cases=[
        ('איך חוזרים אוטומטית אחרי התנתקות אימות','התחברות שנפלה מחלימה בלי לחזור למסך','הכנת טבלת Excel'),
        ('צריך RTL והנגשה במקלדת למסמך עברי','עיצוב מימין לשמאל ונגישות למקלדת','טבלת מחירים'),
        ('עצור את העבודה באמצע הריצה','ביטול משימה פעילה עם ניקוי worker','חישוב קוד צבעים'),
        ('run the two reviews in parallel','ביקורת כפולה במקביל','סדר שקפים במצגת'),
        ('סנכרניזציה של זיכרון','סנכרון וסילוק כפילויות בזיכרון','איכות תמונה'),
        ('execute code with isolated WASI','בדיקה מבודדת בתוך wasmtime','עריכת כותרת הטבלה'),
        ('בדוק מקור וטענות עובדתיות','אישור טענה מול evidence ו-citation','יצירת לוגו'),
    ]

    def test_semantic_top_one_improves_without_old_regression(self):
        improved=baseline=0
        for query,*items in self.cases:
            expected=items[0]
            old=lexical_baseline(query,items)
            new=p.rank_context(query,items)
            baseline+=bool(old and items[old[0]]==expected)
            improved+=bool(new and items[new[0]]==expected)
        self.assertGreaterEqual(improved,baseline+3)
        self.assertEqual(improved,len(self.cases))

    def test_existing_exact_retrieval_remains(self):
        self.assertEqual(p.rank_context('מצגת',['Excel table','PowerPoint slides']),[1])
        self.assertEqual(p.relevant('תיקון dev/backend.py',['two','Build the dev/backend.py file'],1)[0],'Build the dev/backend.py file')

    def test_fuzzy_work_is_bounded_for_large_prompts(self):
        query=' '.join('term%04d'%i for i in range(1500))
        items=[' '.join('candidate%04d'%i for i in range(80)) for _ in range(12)]
        with patch.object(p,'ngram_similarity',wraps=p.ngram_similarity) as similarity:
            p.rank_context(query,items)
        self.assertLessEqual(similarity.call_count,24*48*len(items))


if __name__=='__main__':unittest.main()
