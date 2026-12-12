"""Web page for the camera's plate list: add, replace, remove, search.

On Vercel, api/index.py serves this Handler. To try it on your own computer:
    .venv/bin/python app.py      then open http://127.0.0.1:8080
"""
import base64
import html
import os
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import requests

import lpr

PAGE = """<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ניהול רכבים - מצלמת חניה</title>
<style>
 body{{font-family:-apple-system,Segoe UI,Arial,sans-serif;background:#f4f5f7;margin:0;color:#1d1f23}}
 main{{max-width:520px;margin:28px auto;padding:0 12px}}
 h1{{font-size:22px;margin:0 0 14px}}
 .tabs{{display:flex;gap:6px;margin-bottom:12px}}
 .tabs a{{flex:1;text-align:center;padding:9px 4px;border-radius:8px;background:#e7e9ed;color:#1d1f23;text-decoration:none;font-weight:600}}
 .tabs a.on{{background:#2563eb;color:#fff}}
 section{{background:#fff;border-radius:12px;padding:22px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
 label{{display:block;font-weight:600;margin:14px 0 6px}}
 label small{{font-weight:400;color:#666}}
 input[type=text]{{width:100%;box-sizing:border-box;font-size:18px;padding:10px 12px;border:1px solid #c9ccd1;border-radius:8px}}
 .seg{{display:flex;gap:8px}} .seg label{{flex:1;margin:0;font-weight:500;border:1px solid #c9ccd1;border-radius:8px;padding:10px;text-align:center;cursor:pointer}}
 .seg input{{display:none}} .seg label:has(input:checked){{border-color:#2563eb;background:#eff4ff;font-weight:700}}
 button{{width:100%;margin-top:22px;font-size:18px;padding:12px;border:0;border-radius:8px;background:#2563eb;color:#fff;cursor:pointer}}
 button.danger{{background:#dc2626}}
 .msg{{padding:12px 14px;border-radius:8px;margin-bottom:12px;line-height:1.5;overflow-x:auto}}
 .ok{{background:#e8f6ec;color:#14532d}} .err{{background:#fdecec;color:#7f1d1d}} .info{{background:#fff7e0;color:#713f12}}
 table{{border-collapse:collapse;font-size:13px;margin-top:8px;background:#fff}} td,th{{border:1px solid #ddd;padding:4px 7px;white-space:nowrap}}
 .note{{font-size:13px;color:#555;margin-top:14px}}
 label.test{{font-weight:400;font-size:14px;color:#555;margin-top:12px}}
 a.dl{{display:inline-block;margin-top:10px;color:#1d4ed8}}
 fieldset.login{{border:1px solid #e1e3e7;border-radius:8px;margin-top:20px;padding:8px 12px 12px;display:grid;grid-template-columns:1fr 1fr;gap:8px}}
 fieldset.login legend{{font-size:13px;color:#555;padding:0 4px}}
 fieldset.login input{{width:100%;box-sizing:border-box;min-width:0;font-size:15px;padding:8px 10px;border:1px solid #c9ccd1;border-radius:8px}}
</style></head><body><main>
<h1>ניהול רכבים - מצלמת חניה</h1>
<nav class="tabs">{tabs}</nav>
{message}
<section>{body}</section>
<p class="note">כתובת ה-IP והפורט נשמרים רק במכשיר הזה. הסיסמה לא נשמרת באתר.
 <a href="#" id="forget">מחיקת הכתובת מהמכשיר</a><br>אחרי כל שינוי אפשר להוריד עותק של הרשימה הקודמת.</p>
</main>
<script>
// The camera address is remembered in this browser only.
(function () {{
  var fields = ["cam_host", "cam_port"].map(function (n) {{ return document.querySelector("[name=" + n + "]"); }});
  var key = function (el) {{ return "lpr_" + el.name; }};
  try {{ fields.forEach(function (el) {{ el.value = localStorage.getItem(key(el)) || ""; }}); }} catch (e) {{}}
  fields[0].form.addEventListener("submit", function () {{
    try {{ fields.forEach(function (el) {{ localStorage.setItem(key(el), el.value.trim()); }}); }} catch (e) {{}}
  }});
  document.getElementById("forget").addEventListener("click", function (ev) {{
    ev.preventDefault();
    try {{ fields.forEach(function (el) {{ localStorage.removeItem(key(el)); }}); }} catch (e) {{}}
    fields.forEach(function (el) {{ el.value = ""; }});
  }});
}})();
</script></body></html>"""

TABS = [("add", "הוספה"), ("replace", "החלפה"), ("remove", "הסרה"), ("search", "חיפוש")]

STATUS_RADIOS = """<label>סטטוס</label><div class="seg">
 <label><input type="radio" name="status" value="owner" checked>בעלים</label>
 <label><input type="radio" name="status" value="tenant">שוכר</label>
 <label><input type="radio" name="status" value="worker">פועל</label></div>"""

FORMS = {
    "add": """<form method="post" action="/add" autocomplete="off">
 <label for="p">מספר רכב</label><input id="p" name="plate" type="text" inputmode="numeric" required autofocus>
 <label for="a">מספר דירה</label><input id="a" name="apartment" type="text" inputmode="numeric" required>
 """ + STATUS_RADIOS + """
 <label for="n">שם דייר <small>(לא חובה)</small></label><input id="n" name="name" type="text">
 <label for="t">טלפון <small>(לא חובה)</small></label><input id="t" name="phone" type="text" inputmode="tel">
 <button type="submit">הוסף רכב</button></form>""",
    "replace": """<form method="post" action="/replace" autocomplete="off">
 <label for="o">מספר רכב ישן</label><input id="o" name="old_plate" type="text" inputmode="numeric" required autofocus>
 <label for="w">מספר רכב חדש</label><input id="w" name="new_plate" type="text" inputmode="numeric" required>
 <p class="note">הדירה, הסטטוס והשם נשארים כמו שהיו. רק מספר הרכב מתחלף.</p>
 <button type="submit">החלף רכב</button></form>""",
    "remove": """<form method="post" action="/remove" autocomplete="off"
   onsubmit="return confirm('להסיר את הרכב ' + this.plate.value + ' מהמצלמה?')">
 <label for="r">מספר רכב להסרה</label><input id="r" name="plate" type="text" inputmode="numeric" required autofocus>
 <button class="danger" type="submit">הסר רכב</button></form>""",
    "search": """<form method="post" action="/search" autocomplete="off">
 <label for="q">מספר רכב או מספר דירה</label><input id="q" name="q" type="text" inputmode="numeric" required autofocus>
 <button type="submit">חפש</button></form>""",
}


LOGIN = """<fieldset class="login"><legend>כניסה למצלמה</legend>
 <input name="cam_host" type="text" placeholder="כתובת IP" aria-label="כתובת IP" dir="ltr" inputmode="decimal"
  autocomplete="off" pattern="[0-9]{{1,3}}([.][0-9]{{1,3}}){{3}}" title="מספרים ונקודות בלבד, בלי http ובלי פורט" required>
 <input name="cam_port" type="text" placeholder="פורט" aria-label="פורט" dir="ltr" inputmode="numeric"
  autocomplete="off" pattern="[0-9]{{1,5}}" title="מספר הפורט" required>
 <input name="cam_user" type="text" placeholder="שם משתמש" value="{user}" autocomplete="username" required>
 <input name="cam_pass" type="password" placeholder="סיסמה" autocomplete="current-password" required></fieldset>
 {test}<button"""

TEST_BOX = """<label class="test"><input type="checkbox" name="test" value="1"> בדיקה בלבד - להציג את השינוי בלי לשלוח למצלמה</label>
 """


def download(data, name, text):
    b64 = base64.b64encode(data).decode()
    return (f'<a class="dl" download="{html.escape(name, quote=True)}" '
            f'href="data:application/vnd.ms-excel;base64,{b64}">{text}</a>')


def table(headers, rows):
    h = "".join(f"<th>{html.escape(x)}</th>" for x in headers)
    b = "".join("<tr>" + "".join(f"<td>{html.escape(x)}</td>" for x in r) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{b}</table>"


def render(tab="add", message="", user=""):
    tabs = "".join(f'<a href="/{k}" class="{"on" if k == tab else ""}">{v}</a>' for k, v in TABS)
    login = LOGIN.format(user=html.escape(user, quote=True), test="" if tab == "search" else TEST_BOX)
    body = FORMS[tab].replace("<button", login, 1)
    return PAGE.format(tabs=tabs, message=message, body=body).encode("utf-8")


def result_msg(res, done_text):
    backup = download(res["before"], f"plates-before-{res['stamp']}.xls", "הורדת הרשימה הקודמת (גיבוי)")
    if res["dry_run"]:
        new = download(res["new"], f"plates-{res['action']}-{res['stamp']}.xls", "הורדת הקובץ החדש")
        return (f'<div class="msg info">בדיקה בלבד - שום דבר לא נשלח למצלמה. {done_text}'
                f'{table(res["headers"], [res["row"]])}{new}</div>')
    return f'<div class="msg ok">{done_text} השינוי נבדק ברשימת המצלמה.<br>{backup}</div>'


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _same_origin(self):
        # Refuse form posts coming from other websites open in the browser.
        origin = self.headers.get("Origin")
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
        return origin is None or origin in (f"https://{host}", f"http://{host}")

    def _tab(self):
        # On Vercel every address is sent to /api/index, with the original one in ?tab= (see vercel.json).
        path, _, query = self.path.partition("?")
        tab = parse_qs(query).get("tab", [""])[0]
        if tab:
            return tab.strip("/")
        if path.startswith("/api/index"):
            path = path[len("/api/index"):]
        return path.strip("/")

    def do_GET(self):
        tab = self._tab() or "add"
        if tab not in FORMS:
            return self._send(b"Not found", 404)
        self._send(render(tab))

    def do_POST(self):
        if not self._same_origin():
            return self._send(b"Forbidden", 403)
        length = int(self.headers.get("Content-Length", 0))
        f = {k: v[0].strip() for k, v in parse_qs(self.rfile.read(length).decode("utf-8")).items()}
        tab = self._tab()
        if tab not in FORMS:
            return self._send(b"Not found", 404)
        try:
            cfg = lpr.with_login(lpr.load_config(), f.get("cam_host", ""), f.get("cam_port", ""),
                                 f.get("cam_user", ""), f.get("cam_pass", ""))
            cfg["dry_run"] = f.get("test") == "1"
            if tab == "add":
                res = lpr.add_vehicle(f.get("plate", ""), f.get("apartment", ""), f.get("status", ""),
                                      f.get("name", ""), f.get("phone", ""), cfg=cfg)
                msg = result_msg(res, f'הרכב {html.escape(res["plate"])} נוסף.')
            elif tab == "replace":
                res = lpr.replace_vehicle(f.get("old_plate", ""), f.get("new_plate", ""), cfg=cfg)
                msg = result_msg(res, f'הרכב {html.escape(res["old_plate"])} הוחלף ב-{html.escape(res["plate"])}.')
            elif tab == "remove":
                res = lpr.remove_vehicle(f.get("plate", ""), cfg=cfg)
                msg = result_msg(res, f'הרכב {html.escape(res["plate"])} הוסר.')
            else:
                res = lpr.lookup(f.get("q", ""), cfg=cfg)
                if res["rows"]:
                    msg = f'<div class="msg ok">נמצאו {len(res["rows"])}:{table(res["headers"], res["rows"])}</div>'
                else:
                    msg = f'<div class="msg err">לא נמצא. ברשימה {res["total"]} רכבים.</div>'
        except lpr.LprError as e:
            restore = ""
            if e.before:
                restore = "<br>" + download(e.before, "plates-before.xls", "הורדת הרשימה הקודמת (גיבוי)")
            msg = f'<div class="msg err">{html.escape(str(e))}{restore}</div>'
        except requests.RequestException as e:
            print("camera connection failed:", type(e).__name__)  # no address in the logs
            msg = ('<div class="msg err">החיבור למצלמה נכשל או נקטע. יש לבדוק את כתובת ה-IP והפורט, ושהמצלמה מחוברת. '
                   'אם זה קרה בזמן שינוי, כדאי לחפש את הרכב כדי לראות אם השינוי נשמר.</div>')
        except Exception as e:
            traceback.print_exc()
            msg = f'<div class="msg err">שגיאה: {html.escape(type(e).__name__)}</div>'
        self._send(render(tab, msg, f.get("cam_user", "")))


def main():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"Vehicle form running at {url}  (Ctrl+C to stop)")
    if os.environ.get("LPR_NO_BROWSER") != "1":
        webbrowser.open(url)
    server.serve_forever()


if __name__ == "__main__":
    main()
