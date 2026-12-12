"""Talks to the Hikvision ANPR camera and edits its plate list.

Works the way it is done by hand: export the list, change it, import it back,
then export again to check the change is really there.
"""
import datetime as dt
import io
import ipaddress
import json
import os
import re

import requests
from requests.auth import HTTPDigestAuth

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")


class LprError(Exception):
    def __init__(self, msg, before=None):
        super().__init__(msg)
        self.before = before  # the list as it was, when a change may have gone wrong


def load_config():
    if not os.path.exists(CONFIG_PATH):
        raise LprError("config.json is missing.")
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def clean_address(host, port):
    """Check the camera address typed in the form.

    The site is public and connects to whatever address it is given, so only plain
    public IPv4 addresses are accepted: no names, and nothing inside the host's network.
    """
    host, port = (host or "").strip(), (port or "").strip()
    if not host or not port:
        raise LprError("יש להזין כתובת IP ופורט של המצלמה.")
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        raise LprError("כתובת ה-IP לא תקינה. יש להזין מספרים ונקודות בלבד, בלי http ובלי פורט.") from None
    local_test = os.environ.get("LPR_ALLOW_LOCAL") == "1"  # only for trying it on your own computer
    if (not ip.is_global or ip.is_multicast) and not local_test:
        raise LprError("יש להזין את כתובת ה-IP החיצונית של המצלמה, לא כתובת פנימית.")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise LprError("הפורט לא תקין.")
    return str(ip), int(port)


def with_login(cfg, host, port, username, password):
    """Add the camera address and login typed in the form. None of it is stored."""
    host, port = clean_address(host, port)
    if not username or not password:
        raise LprError("יש להזין שם משתמש וסיסמה של המצלמה.")
    return {**cfg, "camera": {**cfg["camera"], "host": host, "port": port,
                              "username": username, "password": password}}


# ---------------------------------------------------------------- camera

class Camera:
    def __init__(self, cfg):
        c = cfg["camera"]
        self.base = f"{c.get('scheme', 'http')}://{c['host']}:{c['port']}"
        self.path = c["list_path"].format(channel=c.get("channel", 1))
        self.import_method = c.get("import_method", "PUT").upper()
        self.auth = HTTPDigestAuth(c["username"], c["password"])
        self.timeout = c.get("timeout", 30)

    def _check(self, r, what):
        if r.status_code == 401:
            raise LprError(f"{what}: the camera rejected the username/password (401).")
        if r.status_code >= 300:
            raise LprError(f"{what}: camera answered HTTP {r.status_code}.")

    def export_list(self):
        r = requests.get(self.base + self.path, auth=self.auth, timeout=self.timeout,
                         allow_redirects=False)
        self._check(r, "Export")
        if not r.content:
            raise LprError("Export: the camera returned an empty file.")
        return r.content

    def import_list(self, data):
        r = requests.request(self.import_method, self.base + self.path, data=data,
                             headers={"Content-Type": "application/vnd.ms-excel"},
                             auth=self.auth, timeout=self.timeout, allow_redirects=False)
        self._check(r, "Import")
        m = re.search(r"<statusCode>(\d+)</statusCode>", r.text)  # ISAPI: 1 = OK
        if m and m.group(1) != "1":
            raise LprError(f"Import: the camera refused the file: {r.text[:300]}")


# ---------------------------------------------------------------- the list file

def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


class PlateList:
    """The camera's .xls list. Every cell is kept as text, like the camera writes it."""

    def __init__(self, data, cfg):
        import xlrd
        if data[:4] != b"\xd0\xcf\x11\xe0":
            raise LprError("The address answered, but not with a plate list. Check the IP and port.")
        ws = xlrd.open_workbook(file_contents=data).sheet_by_index(0)
        self.sheet_name = ws.name
        self.headers = [_text(ws.cell_value(0, c)) for c in range(ws.ncols)]
        self.rows = []
        for r in range(1, ws.nrows):
            row = [_text(ws.cell_value(r, c)) for c in range(ws.ncols)]
            if any(row):
                self.rows.append(row)
        self.cfg = cfg
        self.col = {}
        for role, header in cfg["columns"].items():
            if header not in self.headers:
                raise LprError(f"Column '{header}' ({role}) is not in the camera's file. "
                               f"Columns found: {', '.join(self.headers)}")
            self.col[role] = self.headers.index(header)

    def get(self, row, role):
        return row[self.col[role]]

    def set(self, row, role, value):
        row[self.col[role]] = value

    def find(self, plate):
        return [r for r in self.rows if normalize_plate(self.get(r, "plate")) == plate]

    def by_apartment(self, apartment):
        return [r for r in self.rows if self.get(r, "apartment") == apartment.strip()]

    def renumber(self):
        if "no" in self.col:
            for i, r in enumerate(self.rows, 1):
                self.set(r, "no", str(i))

    def to_bytes(self):
        import xlwt
        wb = xlwt.Workbook(encoding="utf-8")
        ws = wb.add_sheet(self.sheet_name or "sheet1")
        text = xlwt.easyxf(num_format_str="@")
        for c, h in enumerate(self.headers):
            ws.write(0, c, h, text)
        for r, row in enumerate(self.rows, 1):
            for c, v in enumerate(row):
                ws.write(r, c, v, text)
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()


def normalize_plate(plate):
    return re.sub(r"[\s\-.]", "", str(plate)).upper()


# ---------------------------------------------------------------- changes

def _commit(cam, before, plist, action, check, cfg):
    """Import the changed list, then export again and run `check` on the result.

    Nothing is written to disk (the website host has none). The previous list is
    returned so the page can offer it as a download, for restoring if needed.
    """
    new_bytes = plist.to_bytes()
    out = {"dry_run": bool(cfg.get("dry_run")), "before": before, "new": new_bytes,
           "stamp": dt.datetime.now().strftime("%Y%m%d-%H%M%S"), "action": action}
    if out["dry_run"]:
        return out
    cam.import_list(new_bytes)
    ok = check(PlateList(cam.export_list(), cfg))
    print(f"LPR change {out['stamp']} {action} by {cfg['camera']['username']}: {'ok' if ok else 'NOT VERIFIED'}")
    if not ok:
        raise LprError("המצלמה קיבלה את הקובץ, אבל השינוי לא מופיע ברשימה כשמורידים אותה שוב. "
                       "אפשר להוריד כאן את הרשימה הקודמת ולייבא אותה במצלמה.", before=before)
    return out


def _new_row(plist, plate, apartment, status, name, phone):
    cfg = plist.cfg
    row = [""] * len(plist.headers)
    for role, value in cfg["new_row_defaults"].items():
        plist.set(row, role, value)
    plist.set(row, "plate", plate)
    plist.set(row, "apartment", apartment)
    plist.set(row, "status", cfg["status_values"][status])
    if name and "name" in plist.col:
        plist.set(row, "name", name)
    if phone and "phone" in plist.col:
        plist.set(row, "phone", phone)
    return row


def _clean_inputs(cfg, plate, apartment, status):
    plate = normalize_plate(plate)
    if not plate:
        raise LprError("מספר רכב ריק.")
    if not re.fullmatch(r"[0-9A-Z]{4,10}", plate):
        raise LprError(f"מספר רכב לא תקין: {plate}")
    apartment = (apartment or "").strip()
    if not apartment:
        raise LprError("מספר דירה ריק.")
    if status not in cfg["status_values"]:
        raise LprError("יש לבחור בעלים או שוכר.")
    return plate, apartment


def add_vehicle(plate, apartment, status, name="", phone="", cfg=None):
    cfg = cfg or load_config()
    plate, apartment = _clean_inputs(cfg, plate, apartment, status)
    cam = Camera(cfg)
    before = cam.export_list()
    plist = PlateList(before, cfg)
    if plist.find(plate):
        raise LprError(f"הרכב {plate} כבר ברשימה (דירה {plist.get(plist.find(plate)[0], 'apartment') or '?'}).")
    row = _new_row(plist, plate, apartment, status, name.strip(), phone.strip())
    plist.rows.append(row)
    plist.renumber()
    res = _commit(cam, before, plist, f"add-{plate}",
                  lambda after: bool(after.find(plate)), cfg)
    return {**res, "plate": plate, "headers": plist.headers, "row": row}


def remove_vehicle(plate, cfg=None):
    cfg = cfg or load_config()
    plate = normalize_plate(plate)
    if not plate:
        raise LprError("מספר רכב ריק.")
    cam = Camera(cfg)
    before = cam.export_list()
    plist = PlateList(before, cfg)
    removed = plist.find(plate)
    if not removed:
        raise LprError(f"הרכב {plate} לא נמצא ברשימה.")
    plist.rows = [r for r in plist.rows if r not in removed]
    plist.renumber()
    res = _commit(cam, before, plist, f"remove-{plate}",
                  lambda after: not after.find(plate), cfg)
    return {**res, "plate": plate, "headers": plist.headers, "row": removed[0], "count": len(removed)}


def replace_vehicle(old_plate, new_plate, cfg=None):
    """Swap a plate for a new one; apartment, status, name etc. stay as they were."""
    cfg = cfg or load_config()
    old_plate, new_plate = normalize_plate(old_plate), normalize_plate(new_plate)
    if not old_plate or not new_plate:
        raise LprError("יש למלא מספר רכב ישן וחדש.")
    if not re.fullmatch(r"[0-9A-Z]{4,10}", new_plate):
        raise LprError(f"מספר רכב לא תקין: {new_plate}")
    cam = Camera(cfg)
    before = cam.export_list()
    plist = PlateList(before, cfg)
    rows = plist.find(old_plate)
    if not rows:
        raise LprError(f"הרכב {old_plate} לא נמצא ברשימה.")
    if plist.find(new_plate):
        raise LprError(f"הרכב {new_plate} כבר ברשימה.")
    for r in rows:
        plist.set(r, "plate", new_plate)
        for role in ("expiry", "group"):
            if role in cfg["new_row_defaults"] and role in plist.col:
                plist.set(r, role, cfg["new_row_defaults"][role])
    res = _commit(cam, before, plist, f"replace-{old_plate}-{new_plate}",
                  lambda after: bool(after.find(new_plate)) and not after.find(old_plate), cfg)
    return {**res, "plate": new_plate, "old_plate": old_plate, "headers": plist.headers, "row": rows[0]}


def lookup(query, cfg=None):
    """Cars by plate or by apartment number."""
    cfg = cfg or load_config()
    plist = PlateList(Camera(cfg).export_list(), cfg)
    q = query.strip()
    rows = plist.find(normalize_plate(q)) or plist.by_apartment(q)
    return {"headers": plist.headers, "rows": rows, "total": len(plist.rows)}
