import sys,unittest,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).parent))
import pilot_chat as pilot

# Routing evaluation. Baseline (previous first-match regex) accuracy is recorded for comparison.
# A and B were written before the scored router; the first runs scored 25/40 and 12/30.
# C was written blind and scored 20/36 on the old router and 29/36 on the first scored router
# (patterns were generalized afterwards, so C is now a regression set, not independent evidence).
A=(
 ('השווה בין SQLite ל-Postgres עבור אפליקציה קטנה', 'compare'),
 ("מה עדיף לילד בכיתה ה': לימוד פסנתר או גיטרה?", 'compare'),
 ('Should I pick React or Svelte for a dashboard? Weigh the tradeoffs', 'compare'),
 ('למה השמיים כחולים?', 'explain'),
 ('תסביר לי איך עובדת ריבית דריבית', 'explain'),
 ('Explain why the moon has phases', 'explain'),
 ('What is entropy in plain words?', 'explain'),
 ('כתוב לי שיר קצר על הים בסתיו', 'creative'),
 ('תן לי חמישה רעיונות לשם של בית קפה', 'creative'),
 ('Brainstorm slogans for a bakery that opens at 4am', 'creative'),
 ('סיפור קצר על רובוט שלומד לצחוק', 'creative'),
 ('פתור את המשוואה 3x+7=22', 'math'),
 ('Prove that the sum of two even numbers is even', 'math'),
 ('חשב את שטח המעגל ברדיוס 7', 'math'),
 ('בנה תוכנית עבודה לשלושה חודשים להשקת אתר', 'plan'),
 ('Draft a roadmap for migrating our wiki to a new tool', 'plan'),
 ('תכנן לי שבוע לימוד לבחינה בפיזיקה', 'plan'),
 ("יש traceback בסקריפט שלי: KeyError 'user'", 'code'),
 ('תקן את הבאג בפונקציה שמחזירה None', 'code'),
 ('Refactor main.py so it reads config from a JSON file', 'code'),
 ('איך אני מתקין חבילה ב-pip?', 'code'),
 ('תכתוב פונקציית פייתון שממיינת רשימה', 'code'),
 ('מה השעה עכשיו בטוקיו?', 'direct'),
 ('תודה רבה!', 'direct'),
 ('שלום מה נשמע', 'direct'),
 ('תקצר את זה לשני משפטים', 'direct'),
 ('הכן מצגת בת חמש שקופיות על פוטוסינתזה', 'direct'),
 ('תיצור קובץ אקסל עם תקציב חודשי', 'direct'),
 ('Write a README.md for my project', 'code'),
 ('מצא לי מקורות על חיסון נגד שפעת', 'direct'),
 ('מדוע המחיר עולה כשיש יותר ביקוש?', 'explain'),
 ('אל תסביר, רק תן תשובה: כמה זה 12 כפול 13', 'math'),
 ('השוואה בין שלוש שיטות להשקיה בגינה קטנה', 'compare'),
 ('תמצא את השורש של הבעיה: האפליקציה קורסת כשפותחים הגדרות', 'code'),
 ('תעזור לי להחליט האם לעבור דירה או לשפץ', 'compare'),
 ('מה ההבדל בין חוק לתקנה?', 'explain'),
 ('Solve: a train leaves at 9 at 80 km/h, another at 10 at 100 km/h. When do they meet?', 'math'),
 ('ספר לי בדיחה', 'creative'),
 ('חלק את המשימה של ארגון חתונה לשלבים עם תלות ביניהם', 'plan'),
 ('מה המשמעות של המילה אפיסטמולוגיה', 'explain'),
)
B=(
 ('איזה מבין שני הלפטופים כדאי לקנות לסטודנט?', 'compare'),
 ('Which is better for a startup: monolith or microservices?', 'compare'),
 ('עזור לי לבחור בין שלוש הצעות עבודה', 'compare'),
 ('What is the difference between a virus and a bacterium?', 'explain'),
 ('מהו מנגנון הפעולה של אספירין?', 'explain'),
 ('איך עובד מנוע חשמלי?', 'explain'),
 ('Tell me what inflation means', 'explain'),
 ('מדוע לא כדאי לשתות קפה על בטן ריקה', 'explain'),
 ('כמה זה 15% מ-240?', 'math'),
 ('Compute the derivative of x^3 * sin(x)', 'math'),
 ('הוכח שהשורש של 2 אינו רציונלי', 'math'),
 ('Find the probability of two sixes in two dice rolls', 'math'),
 ('כתוב לי בדיחה על מתכנתים', 'creative'),
 ('Invent a name and backstory for a fantasy tavern', 'creative'),
 ('תחשוב על רעיון מקורי למתנה ליום הולדת', 'creative'),
 ('Write a haiku about monsoon season', 'creative'),
 ('סדר לי תוכנית אימונים ל-8 שבועות לריצת 10 ק"מ', 'plan'),
 ('Plan the steps to launch a podcast, with dependencies', 'plan'),
 ('מהו סדר הפעולות הנכון למעבר לענן?', 'plan'),
 ('האתר שלי מחזיר שגיאה 500 אחרי הפריסה', 'code'),
 ('how do I undo my last git commit', 'code'),
 ('תכתוב סקריפט bash שמגבה תיקייה', 'code'),
 ('npm install נכשל עם ERESOLVE', 'code'),
 ('What does this stack trace mean: NullPointerException at Main.java:12', 'code'),
 ('מה מזג האוויר מחר בחיפה?', 'direct'),
 ('בוקר טוב', 'direct'),
 ('תרגם לאנגלית: אני אוהב ללמוד', 'direct'),
 ('Thanks, that helped', 'direct'),
 ('איך קוראים לבירה של אוסטרליה', 'direct'),
 ('תן לי את הסיכום בשורה אחת', 'direct'),
)
C=(
 ('מה עדיף לטיול משפחתי: חופשה בצפון או בדרום?', 'compare'),
 ('Compare PostgreSQL and MongoDB for storing user events', 'compare'),
 ('עזור לי להחליט איזה רכב כדאי לקנות', 'compare'),
 ('Is it smarter to rent or buy in a city with high prices? Weigh both', 'compare'),
 ('מה היתרונות והחסרונות של עבודה מהבית?', 'compare'),
 ('מדוע הים מלוח?', 'explain'),
 ('Explain how vaccines train the immune system', 'explain'),
 ("תסביר מה זה בלוקצ'יין בלי מונחים טכניים", 'explain'),
 ('What causes the northern lights?', 'explain'),
 ('איך עובד כרטיס אשראי?', 'explain'),
 ("מה ההבדל בין מרצ'נט לבנק?", 'explain'),
 ('חשב כמה זה 18 כפול 27', 'math'),
 ('Integrate x^2 from 0 to 3', 'math'),
 ('פתור: אם 2x-5=11 מה x?', 'math'),
 ('Show that there are infinitely many primes', 'math'),
 ('הכן לי סיפור לפני שינה על ארנב אמיץ', 'creative'),
 ('Give me a catchy tagline for a bike repair shop', 'creative'),
 ('תמציא חידה על שעון', 'creative'),
 ('Compose a limerick about a forgetful cat', 'creative'),
 ('סדר לי לוח זמנים להכנה לפסח כולל תלות בין המשימות', 'plan'),
 ('Outline a phased plan to move our team to remote work', 'plan'),
 ('איך לתכנן שבוע עבודה כשיש שלוש מועדים סופיים', 'plan'),
 ('Write a roadmap for learning Rust in six months', 'plan'),
 ('המשתנה undefined בקוד ה-JavaScript שלי, מה לעשות?', 'code'),
 ('the docker container exits immediately after start', 'code'),
 ('הטסט נכשל עם AssertionError בשורה 40', 'code'),
 ('Add input validation to the signup function', 'code'),
 ('תוסיף כפתור התנתקות לאפליקציה בקובץ app.js', 'code'),
 ('מה הבירה של קנדה?', 'direct'),
 ('שלום, תוכל לעזור לי?', 'direct'),
 ("Translate 'good night' to French", 'direct'),
 ('אוקיי, מעולה', 'direct'),
 ('תקצר לי את הפסקה הזאת', 'direct'),
 ('מה שמו של הנשיא הראשון של ארה"ב', 'direct'),
 ('תעביר את זה לטון רשמי', 'direct'),
 ('Hi, who are you?', 'direct'),
)

class Routing(unittest.TestCase):
    def check(self,cases):
        wrong=[(q,g,pilot.intent(q)) for q,g in cases if pilot.intent(q)!=g]
        self.assertEqual(wrong,[])
    def test_sets(self):
        for cases in (A,B,C):self.check(cases)
    def test_negated_explanation_and_plural_programmers(self):
        self.assertNotEqual(pilot.intent('אל תסביר, רק תן תשובה: כמה זה 12 כפול 13'),'explain')
        self.assertNotEqual(pilot.intent('כתוב לי בדיחה על מתכנתים'),'code')
    def test_ties_keep_code_first(self):
        self.assertEqual(pilot.intent('fix the python traceback and explain why'),'code')

if __name__=='__main__':unittest.main()
