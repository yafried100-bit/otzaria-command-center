# Otzaria Command Center: סנכרון נתונים

הריפו הזה מזין את לוח הניהול של Otzaria (Engineering Command Center) בנתונים מ-GitHub.

## מה הוא עושה

פעם בחצי שעה רץ GitHub Action אחד ([`sync.yml`](.github/workflows/sync.yml)) שמבצע שני דברים:

1. **קורא** את הנתונים הציבוריים של הארגון: רשימת המאגרים, ה-Issues, ה-Pull Requests, אבני הדרך (Milestones), הגרסאות (Releases) וה-Labels. הקריאה נעשית רק בבקשות `GET`, דרך [`sync/fetch_snapshot.py`](sync/fetch_snapshot.py).
2. **שומר** את התוצאה כקובץ אחד, `snapshot.json`, בענף `data` של הריפו הזה בלבד.

## מה הוא לא עושה

- לא יוצר, לא עורך ולא מוחק שום Issue, PR או קובץ במאגרים אחרים.
- לא משתמש בשום Token או Secret מלבד ה-`GITHUB_TOKEN` המובנה ש-GitHub נותנת לכל Action.
- לא קורא מאגרים פרטיים. ה-`GITHUB_TOKEN` של ריפו אחד לא מקבל גישה אליהם.
- לא שולח נתונים לשום שרת. הקובץ נשאר ב-GitHub.

## הרשאות

ההרשאה היחידה שה-Action מבקש היא `contents: write`, והיא חלה רק על הריפו הזה. היא נדרשת כדי לדחוף את `snapshot.json` לענף `data`. כל השאר הוא קריאה של מידע ציבורי.

## הגדרות

- **מאגרים:** כל המאגרים הציבוריים בארגון, בלי מאגרים בארכיון ובלי Forks. כדי לכלול Forks, מוסיפים `--include-forks` לשורת ההרצה ב-`sync.yml`.
- **היסטוריה:** כל הפריטים הפתוחים, ופריטים סגורים מ-120 הימים האחרונים (`--days 120`).
- **תדירות:** כל 30 דקות. אפשר להריץ ידנית מלשונית Actions, בכפתור "Run workflow".

## בדיקה ראשונה

אחרי האישור: Actions ← Sync snapshot ← Run workflow. אם הריצה הצליחה, יופיע ענף `data` עם הקובץ `snapshot.json`, ובלוג הריצה תופיע שורה כמו `repos=… issues=… prs=…`.
