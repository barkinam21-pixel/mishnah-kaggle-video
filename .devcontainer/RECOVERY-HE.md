# Hermes — מסלול התאוששות מינימלי אחרי הפעלה ידנית

**סטטוס:** ה-Codespace `fluffy-disco-xr9x5v466q99h9qw` כבוי (`Shutdown`). אין להפעיל אותו אוטומטית. בר מפעיל ידנית או מבקש מ-Dot להפעיל. אין להשתמש ב-SSH/rebuild/חיוב נוסף. אין לגעת בעוגיות/סודות.

## 1. תנאי פתיחה (חובה, fail closed)
לפני כל שימוש במודל או בפריסה, ודא שהאימות הרשמי והתקציב עדיין תקינים באמצעים המאומתים הקיימים:
- חשבון GitHub רשמי `barkinam21-pixel`, בעל תשלום תואם, ו-`Codespaces $0.00 Usage blocked`.
- יתרת compute/storage חיובית (למשל מהמסך `settings/billing/usage` בפורמט החדש: `12.90 hours` 2-core, `22.05 hours` 4-core, `14.21 gigabyte-months`, net `$0.00`).
- שלושת חלונות Go פתוחים ומתגי `Use balance`/`Extra usage` כבויים.
- אם משהו חסר או לא מזוהה — לא מפעילים ולא מריצים מודל. אין לעקוף את `verify_owner()` או את `pilot_quota`.

## 2. הפעלה ידנית
בר מפעיל את ה-Codespace דרך GitHub (או מבקש מ-Dot). **`pilot_launch.py` הראשי לא מפעיל Codespace כבוי יותר** — אם הוא כבוי הוא עוצר עם הודעה `Start it manually`.

## 3. פריסה חד-פעמית של התיקון (אחרי ש-Codespace עלה ל-Available)
ה-workspace עדיין במצב ישן. בצע פעם אחת בתוך טרמינל ה-Codespace (למשל VS Code web terminal). הפקודה לא נוגעת ב-`pilot-chat.sqlite` או ב-`pilot-work`:

```bash
cd /workspaces/mishnah-kaggle-video && git pull --ff-only origin hermes-lab-ad71824 && python3 .devcontainer/deploy_pilot.py --ref "$(git rev-parse HEAD)" && bash .devcontainer/pilot-start.sh
```

מה קורה:
- `git pull --ff-only` מעדכן את ה-workspace ל-HEAD של הענף (כולל `pilot-start.sh` החדש, `deploy_pilot.py`, `pilot_renew.py`).
- `deploy_pilot.py` מאמת 8 קבצים + `SHA256SUMS`, שומר גיבוי `before-<ref>.py`, מעביר את `current-chat.py` ל-release החדש תחת `releases/<ref>/` ושומר על כל ה-DB/קבצים.
- `pilot-start.sh` מפעיל את ה-release הנוכחי; השרת עושה bind ל-`127.0.0.1:8765` ומחזיר **503** לכל בקשה עד שהפורט מאומת `private`.

## 4. אימות כניסה
1. ודא שפורט 8765 מועבר ופרטי:
   ```bash
   gh codespace ports -c fluffy-disco-xr9x5v466q99h9qw --json sourcePort,visibility
   ```
   חייב להופיע `{"sourcePort":8765,"visibility":"private"}`. אם חסר — פתח/רענן את VS Code web של ה-Codespace פעם אחת כדי שה-`forwardPorts: [8765]` החדש יוחל.
2. בדוק מול השרת (מתוך ה-Codespace או אחרי אימות GitHub):
   - `/ready` מחזיר `200`, `X-Hermes-Ready: 1`, `X-Hermes-Release: <full-ref>` ו-`X-Hermes-SHA256:<sha256 של pilot_chat.py>`.
   - `/entry` מחזיר `200` עם `X-Hermes-Page: 1`.
   - אם `/ready` מחזיר 503 — הפורט עדיין לא אומת פרטי; המתן/פתח VS Code web. אין לעקוף.
3. פתחו את הקישור במחשב ובטלפון: `https://fluffy-disco-xr9x5v466q99h9qw-8765.app.github.dev/entry`.

## 5. שמירת גישה למודל (renewal)
`owner-meters.json` תקף ל-180 שניות; `pilot_quota` דורש observation טרי (≤90 שנ׳ בשליחה). להפעלה מתמשכת:
- הפעילו את ה-launcher הראשי במחשב **רק אחרי שה-Codespace כבר Available** (הוא יבדוק בעלים/$0/Go/יתרה, יתחבר ל-`/entry` ויפעיל את לולאת החידוש דרך טרמינל VS Code web מאומת; אין wake אוטומטי).
- אם ה-launcher לא רץ — המודל יעצר אחרי 180 שנ׳ (fail closed). אין לעקוף את `verify_owner`/`pilot_quota`.
- מסלול SSH נשמר אופציונלית (`HERMES_RENEW_CHANNEL=ssh`) אך אין sshd בתמונה; ברירת המחדל היא ערוץ הטרמינל המאומת.

## 6. אם משהו נכשל
- פריסה נכשלה לפני החלפת symlink: ה-release הקודם וה-DB לא נגעו; בדוק `pilot-start.log` תחת `~/.agent-cloud-pilot-v11/hermes-go-profile/`.
- פריסה החליפה symlink אך השרת לא עולה: הפעל מחדש `bash .devcontainer/pilot-start.sh` אחרי אימות פורט/Release; אין לדרוס DB או להריץ rebuild (rebuild עלול למחוק את פרופיל ה-home).
- 404 מתמשך למרות `/ready` פנימי: בדוק `gh codespace ports` והוסף/רענן VS Code web כדי להחיל forwardPorts.

## 7. אחרי שהכניסה עובדת
בדוק תשובת מודל אמיתית קצרה, שליחת הודעה שנייה באותה שיחה, שמירת היסטוריה אחרי ניתוק/חיבור מחדש, וכניסה מ-Android. רק אז להכריז הצלחה. בסיום עצור את ה-Codespace ידנית כדי לא לבזבז שעות.
