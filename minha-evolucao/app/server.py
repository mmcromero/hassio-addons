"""Minha Evolução: app web privado para Home Assistant, sem dependências externas."""
from __future__ import annotations

import html
import hmac
import json
import math
import os
import pwd
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

VERSION = "0.1.1"
PORT = int(os.environ.get("PORT", "8099"))
DB_PATH = Path(os.environ.get("MINHA_EVOLUCAO_DB", str(Path(os.environ.get("MINHA_EVOLUCAO_DATA_DIR", "/data")) / "minha-evolucao.db")))
PROXY_IP = "172.30.32.2"
INGRESS_PREFIX = "/api/hassio_ingress/"
MAX_BODY = 64 * 1024
MEASURES = {"weight_kg": (0.1, 500), "bust_cm": (1, 300), "waist_cm": (1, 300), "abdomen_cm": (1, 300), "hips_cm": (1, 300), "thigh_right_cm": (1, 200), "thigh_left_cm": (1, 200), "shoulders_cm": (1, 300)}
STATUSES = {"planned", "completed", "skipped", "rescheduled"}
UNITS = {"kg", "lb", "elástico", "peso corporal", "outro"}
DAYS = {0, 1, 2, 3, 4, 5, 6}

class ApiError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def number(value, field, low, high):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ApiError(400, "invalid_field", f"{field}: número inválido.")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_field", f"{field}: número inválido.")
    if not math.isfinite(result) or result < low or result > high:
        raise ApiError(400, "invalid_field", f"{field}: use um valor entre {low:g} e {high:g}.")
    return round(result, 3)


def integer(value, field, low, high):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ApiError(400, "invalid_field", f"{field}: inteiro inválido.")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_field", f"{field}: inteiro inválido.")
    if str(value).strip() not in (str(result), f"{result}.0") or not low <= result <= high:
        raise ApiError(400, "invalid_field", f"{field}: use um inteiro entre {low} e {high}.")
    return result


def text(value, field, limit, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ApiError(400, "invalid_field", f"{field}: texto inválido.")
    value = value.strip()
    if required and not value:
        raise ApiError(400, "invalid_field", f"{field}: campo obrigatório.")
    if len(value) > limit:
        raise ApiError(400, "invalid_field", f"{field}: limite de {limit} caracteres.")
    return value


def iso_date(value, field):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_field", f"{field}: use uma data válida no formato AAAA-MM-DD.")


def ratio(row):
    waist, hips = row.get("waist_cm"), row.get("hips_cm")
    row["waist_hip_ratio"] = round(waist / hips, 3) if waist is not None and hips not in (None, 0) else None
    return row


class Store:
    def __init__(self, path=DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY CHECK(id=1), display_name TEXT NOT NULL DEFAULT '', age INTEGER, height_cm REAL, updated_at TEXT NOT NULL);
            INSERT OR IGNORE INTO profile(id, updated_at) VALUES(1, CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS measurements(id INTEGER PRIMARY KEY AUTOINCREMENT, measured_on TEXT NOT NULL, weight_kg REAL, bust_cm REAL, waist_cm REAL, abdomen_cm REAL, hips_cm REAL, thigh_right_cm REAL, thigh_left_cm REAL, shoulders_cm REAL, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS measurements_date ON measurements(measured_on DESC, id DESC);
            CREATE TABLE IF NOT EXISTS workout_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT, scheduled_for TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','completed','skipped','rescheduled')), completed_at TEXT, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS workout_sets(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL REFERENCES workout_sessions(id) ON DELETE CASCADE, exercise_name TEXT NOT NULL, set_number INTEGER NOT NULL, reps INTEGER NOT NULL, resistance REAL, resistance_unit TEXT NOT NULL DEFAULT 'kg', rpe REAL, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, UNIQUE(session_id, exercise_name, set_number));
            CREATE TABLE IF NOT EXISTS training_preferences(id INTEGER PRIMARY KEY CHECK(id=1), sessions_per_week INTEGER NOT NULL DEFAULT 3, days_json TEXT NOT NULL DEFAULT '[]', preferred_time TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
            INSERT OR IGNORE INTO training_preferences(id, updated_at) VALUES(1, CURRENT_TIMESTAMP);
            PRAGMA user_version=1;
            """)

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=5000")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def profile(self):
        with self.db() as con:
            return dict(con.execute("SELECT display_name,age,height_cm,updated_at FROM profile WHERE id=1").fetchone())

    def save_profile(self, data):
        old = self.profile()
        name = text(data.get("display_name", old["display_name"]), "display_name", 80)
        age = integer(data.get("age", old["age"]), "age", 13, 120)
        height = number(data.get("height_cm", old["height_cm"]), "height_cm", 80, 250)
        with self.db() as con:
            con.execute("UPDATE profile SET display_name=?,age=?,height_cm=?,updated_at=? WHERE id=1", (name, age, height, now_utc()))
        return self.profile()

    def measurements(self):
        with self.db() as con:
            rows = con.execute("SELECT * FROM measurements ORDER BY measured_on DESC,id DESC LIMIT 100").fetchall()
        return [ratio(dict(row)) for row in rows]

    def add_measurement(self, data):
        measured_on = iso_date(data.get("measured_on", date.today().isoformat()), "measured_on")
        values = {key: number(data.get(key), key, *limits) for key, limits in MEASURES.items()}
        if all(value is None for value in values.values()):
            raise ApiError(400, "empty_measurement", "Informe pelo menos uma medida.")
        notes = text(data.get("notes", ""), "notes", 1000)
        columns = ["measured_on", *MEASURES, "notes", "created_at"]
        params = [measured_on, *values.values(), notes, now_utc()]
        with self.db() as con:
            cur = con.execute(f"INSERT INTO measurements({','.join(columns)}) VALUES({','.join('?' for _ in columns)})", params)
            row = dict(con.execute("SELECT * FROM measurements WHERE id=?", (cur.lastrowid,)).fetchone())
        return ratio(row)

    def sessions(self):
        with self.db() as con:
            return [dict(row) for row in con.execute("SELECT * FROM workout_sessions ORDER BY scheduled_for DESC,id DESC LIMIT 100")]

    def add_session(self, data):
        day = iso_date(data.get("scheduled_for"), "scheduled_for")
        title = text(data.get("title"), "title", 100, True)
        status = data.get("status", "planned")
        if not isinstance(status, str) or status not in STATUSES:
            raise ApiError(400, "invalid_field", "status inválido.")
        notes = text(data.get("notes", ""), "notes", 1000)
        stamp = now_utc()
        with self.db() as con:
            cur = con.execute("INSERT INTO workout_sessions(scheduled_for,title,status,completed_at,notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (day,title,status,stamp if status == "completed" else None,notes,stamp,stamp))
            return dict(con.execute("SELECT * FROM workout_sessions WHERE id=?", (cur.lastrowid,)).fetchone())

    def update_session(self, session_id, data):
        with self.db() as con:
            old = con.execute("SELECT * FROM workout_sessions WHERE id=?", (session_id,)).fetchone()
            if not old:
                raise ApiError(404, "not_found", "Treino não encontrado.")
            old = dict(old)
            day = iso_date(data.get("scheduled_for", old["scheduled_for"]), "scheduled_for")
            title = text(data.get("title", old["title"]), "title", 100, True)
            status = data.get("status", old["status"])
            if not isinstance(status, str) or status not in STATUSES:
                raise ApiError(400, "invalid_field", "status inválido.")
            notes = text(data.get("notes", old["notes"]), "notes", 1000)
            completed = old["completed_at"]
            if status == "completed" and not completed:
                completed = now_utc()
            if status != "completed":
                completed = None
            con.execute("UPDATE workout_sessions SET scheduled_for=?,title=?,status=?,completed_at=?,notes=?,updated_at=? WHERE id=?", (day,title,status,completed,notes,now_utc(),session_id))
            return dict(con.execute("SELECT * FROM workout_sessions WHERE id=?", (session_id,)).fetchone())

    def sets(self, session_id):
        with self.db() as con:
            if not con.execute("SELECT 1 FROM workout_sessions WHERE id=?", (session_id,)).fetchone():
                raise ApiError(404, "not_found", "Treino não encontrado.")
            return [dict(row) for row in con.execute("SELECT * FROM workout_sets WHERE session_id=? ORDER BY exercise_name,set_number", (session_id,))]

    def add_set(self, session_id, data):
        exercise = text(data.get("exercise_name"), "exercise_name", 100, True)
        series = integer(data.get("set_number"), "set_number", 1, 100)
        reps = integer(data.get("reps"), "reps", 0, 1000)
        if series is None or reps is None:
            raise ApiError(400, "invalid_field", "Informe número da série e repetições.")
        resistance = number(data.get("resistance"), "resistance", 0, 1000)
        unit = data.get("resistance_unit", "kg")
        if not isinstance(unit, str) or unit not in UNITS:
            raise ApiError(400, "invalid_field", "Unidade de resistência inválida.")
        rpe = number(data.get("rpe"), "rpe", 0, 10)
        notes = text(data.get("notes", ""), "notes", 500)
        with self.db() as con:
            if not con.execute("SELECT 1 FROM workout_sessions WHERE id=?", (session_id,)).fetchone():
                raise ApiError(404, "not_found", "Treino não encontrado.")
            try:
                cur = con.execute("INSERT INTO workout_sets(session_id,exercise_name,set_number,reps,resistance,resistance_unit,rpe,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (session_id,exercise,series,reps,resistance,unit,rpe,notes,now_utc()))
            except sqlite3.IntegrityError:
                raise ApiError(409, "duplicate_set", "Esta série já foi registrada.")
            return dict(con.execute("SELECT * FROM workout_sets WHERE id=?", (cur.lastrowid,)).fetchone())

    def preferences(self):
        with self.db() as con:
            row = dict(con.execute("SELECT * FROM training_preferences WHERE id=1").fetchone())
        row["days"] = json.loads(row.pop("days_json"))
        return row

    def save_preferences(self, data):
        old = self.preferences()
        count = integer(data.get("sessions_per_week", old["sessions_per_week"]), "sessions_per_week", 1, 7)
        days = data.get("days", old["days"])
        if count is None or not isinstance(days, list) or any(type(d) is not int or d not in DAYS for d in days) or len(set(days)) != len(days):
            raise ApiError(400, "invalid_field", "Frequência ou dias da semana inválidos.")
        time = text(data.get("preferred_time", old["preferred_time"]), "preferred_time", 5)
        if time and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time):
            raise ApiError(400, "invalid_field", "Horário deve usar HH:MM.")
        with self.db() as con:
            con.execute("UPDATE training_preferences SET sessions_per_week=?,days_json=?,preferred_time=?,updated_at=? WHERE id=1", (count,json.dumps(days),time,now_utc()))
        return self.preferences()

    def dashboard(self):
        measurements = self.measurements()
        with self.db() as con:
            count = con.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
            next_row = con.execute("SELECT * FROM workout_sessions WHERE status='planned' AND scheduled_for>=? ORDER BY scheduled_for,id LIMIT 1", (date.today().isoformat(),)).fetchone()
        return {"profile": self.profile(), "latest_measurement": measurements[0] if measurements else None, "measurement_count": count, "next_session": dict(next_row) if next_row else None, "recent_sessions": self.sessions()[:5], "training_preferences": self.preferences()}

CSS = """
:root{color-scheme:light;--ink:#30232b;--muted:#756873;--brand:#89516c;--soft:#f5e8ee;--surface:#fffdfd;--line:#eadde4;--bg:#f7f1f4;font-family:system-ui,-apple-system,'Segoe UI',sans-serif}*{box-sizing:border-box}body{margin:0;min-width:320px;background:var(--bg);color:var(--ink)}.shell{width:min(100% - 24px,960px);margin:auto;padding:22px 0 36px}header{display:flex;align-items:center;gap:12px;margin-bottom:18px}.flower{width:44px;height:44px;border-radius:14px;background:var(--soft);display:grid;place-items:center;color:var(--brand);font-size:26px}h1{font-size:25px;margin:0}h2{font-size:22px;margin:0 0 8px}h3{font-size:16px;margin:0 0 14px}.eyebrow{font-size:10px;letter-spacing:.14em;color:var(--muted);font-weight:800;margin:0 0 5px}.muted,.help{color:var(--muted);font-size:13px;line-height:1.5}.nav{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;padding:5px;border:1px solid var(--line);border-radius:14px;background:white;margin-bottom:18px}.nav a{min-height:44px;display:grid;place-items:center;border-radius:10px;color:var(--muted);font-size:13px;font-weight:700;text-decoration:none}.nav a.active{background:var(--brand);color:white}.subnav{margin-top:-7px;grid-template-columns:repeat(auto-fit,minmax(90px,1fr))}.hero,.card{background:var(--surface);border:1px solid var(--line);border-radius:17px;padding:19px;margin-bottom:14px;box-shadow:0 10px 28px #4a27380b}.hero{background:linear-gradient(125deg,#fffafb,#f5e6ed);display:flex;justify-content:space-between;gap:12px;align-items:center}.hero h2{max-width:560px}.hero p:last-child{margin-bottom:0}.hero-mark{font-size:48px;color:var(--brand)}.grid{display:grid;grid-template-columns:1fr;gap:12px}.form{display:grid;grid-template-columns:1fr;gap:12px}label{display:grid;gap:6px;font-size:13px;font-weight:650}input,select,textarea{width:100%;min-height:44px;border:1px solid #dfd2d9;border-radius:10px;padding:10px 11px;background:white;color:var(--ink);font:inherit}textarea{min-height:70px}input:focus-visible,select:focus-visible,textarea:focus-visible,a:focus-visible,button:focus-visible{outline:3px solid #89516c55;outline-offset:2px}.btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:9px 15px;border:0;border-radius:11px;background:var(--brand);color:white;font-size:13px;font-weight:750;text-decoration:none}.btn.secondary{background:var(--soft);color:var(--brand)}.btn.small{min-height:38px;padding:7px 10px}.actions{display:flex;flex-wrap:wrap;gap:8px}.full{grid-column:1/-1}.days{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}.days label{display:flex;align-items:center;justify-content:center;gap:5px;min-height:40px;border:1px solid var(--line);border-radius:9px;background:#faf5f7}.days input{width:16px;min-height:16px;accent-color:var(--brand)}.metric-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}.metric{padding:10px;border-radius:10px;background:#f8f2f5}.metric small{display:block;color:var(--muted);font-size:10px}.metric strong{font-size:15px}.record{border-top:1px solid var(--line);padding:13px 0}.record:first-child{border-top:0}.record-title{font-weight:750;margin:0 0 4px}.record-meta{font-size:12px;color:var(--muted);margin:0 0 9px}.pill{display:inline-block;border-radius:20px;padding:5px 9px;background:#f5e8ee;color:var(--brand);font-size:11px;font-weight:700}.empty{color:var(--muted);font-size:13px;line-height:1.5}.notice{padding:11px 13px;border-radius:10px;background:#eaf4ed;color:#286847;margin-bottom:14px;font-size:13px}.error{background:#fff0f2;color:#a84454}.footer{text-align:center;color:var(--muted);font-size:11px;padding:15px}.set{padding:8px;background:#f8f2f5;border-radius:8px;font-size:12px;margin:6px 0}.set-form{padding:12px 0;border-top:1px solid var(--line);margin-top:12px}
@media(min-width:640px){.grid,.form{grid-template-columns:repeat(2,minmax(0,1fr))}.days{grid-template-columns:repeat(7,1fr)}.metric-grid{grid-template-columns:repeat(4,1fr)}}@media(max-width:380px){.shell{width:calc(100% - 18px)}.card,.hero{padding:15px}.nav a{font-size:12px}.days{grid-template-columns:repeat(3,1fr)}}
"""


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def fmt(value, unit=""):
    if value is None:
        return "—"
    return f"{value:g}{(' ' + unit) if unit else ''}"


def render_page(store, view="home", notice="", section="", form_data=None, csrf_token=""):
    form_data = form_data or {}
    profile = store.profile()
    measurements = store.measurements()
    sessions = store.sessions()
    prefs = store.preferences()
    latest = measurements[0] if measurements else None
    next_session = next((s for s in reversed(sessions) if s["status"] == "planned" and s["scheduled_for"] >= date.today().isoformat()), None)

    def nav_links(items, active, label, local=False):
        links = []
        for key, caption, href in items:
            cls = "active" if key == active else ""
            current = ' aria-current="page"' if key == active else ""
            links.append(f'<a class="{cls}" href="{href}"{current}>{caption}</a>')
        return f'<nav class="nav {"subnav" if local else ""}" aria-label="{label}">{"".join(links)}</nav>'

    nav = nav_links([("home", "Visão geral", "?view=home"), ("body", "Meu corpo", "?view=body"), ("workouts", "Treinos", "?view=workouts")], view, "Navegação principal")
    parts = []
    if notice:
        notice_class = "notice error" if notice.startswith("Erro:") else "notice"
        parts.append(f'<div class="{notice_class}" role="status">{esc(notice)}</div>')

    if view == "home":
        next_html = f'<p class="record-title">{esc(next_session["title"])}</p><p class="record-meta">{esc(next_session["scheduled_for"])}</p>' if next_session else '<p class="empty">Nenhuma sessão programada ainda.</p>'
        latest_html = '<p class="empty">Registre sua primeira avaliação para iniciar o histórico.</p>'
        if latest:
            latest_html = '<div class="metric-grid">' + "".join(f'<div class="metric"><small>{label}</small><strong>{fmt(latest.get(key),unit)}</strong></div>' for key,label,unit in [("weight_kg","Peso","kg"),("waist_cm","Cintura","cm"),("hips_cm","Quadril","cm"),("waist_hip_ratio","RCQ","")]) + '</div>'
        parts.append(f'<section class="hero"><div><p class="eyebrow">UM PASSO DE CADA VEZ</p><h2>Sua evolução, no seu ritmo.</h2><p class="muted">Um espaço privado para acompanhar treinos, medidas e conquistas reais.</p></div><span class="hero-mark" aria-hidden="true">✿</span></section><div class="grid"><article class="card"><p class="eyebrow">PRÓXIMO TREINO</p>{next_html}<a class="btn secondary" href="?view=workouts&section=history">Abrir treinos</a></article><article class="card"><p class="eyebrow">ÚLTIMA AVALIAÇÃO</p>{latest_html}<a class="btn secondary" href="?view=body&section=history">Ver medidas</a></article></div><article class="card"><h3>Perfil básico</h3><form class="form" method="post" action="?view=home&action=profile"><label>Nome ou apelido<input name="display_name" maxlength="80" value="{esc(form_data.get("display_name", profile["display_name"]))}"></label><label>Idade (anos)<input name="age" type="number" min="13" max="120" value="{esc(form_data.get("age", profile["age"]))}"></label><label>Altura (cm)<input name="height_cm" type="number" min="80" max="250" step="0.1" value="{esc(form_data.get("height_cm", profile["height_cm"]))}"></label><div><button class="btn">Salvar perfil</button></div></form></article>')

    elif view == "body":
        section = section if section in ("register", "history") else "register"
        subnav = nav_links([("register", "Registrar", "?view=body&section=register"), ("history", "Histórico", "?view=body&section=history")], section, "Seção Meu corpo", True)
        if section == "register":
            fields = [("weight_kg","Peso (kg)","0.1","500"),("bust_cm","Busto (cm)","1","300"),("waist_cm","Cintura (cm)","1","300"),("abdomen_cm","Abdômen (cm)","1","300"),("hips_cm","Quadril (cm)","1","300"),("thigh_right_cm","Coxa direita (cm)","1","200"),("thigh_left_cm","Coxa esquerda (cm)","1","200"),("shoulders_cm","Ombros (cm)","1","300")]
            form_fields = "".join(f'<label>{label}<input name="{key}" type="number" min="{low}" max="{high}" step="0.1" inputmode="decimal" value="{esc(form_data.get(key, ""))}"></label>' for key,label,low,high in fields)
            parts.append(f'{subnav}<article class="card"><p class="eyebrow">MEU CORPO</p><h2>Nova avaliação</h2><p class="muted">Preencha apenas as medidas que quiser. Campos em branco são aceitos.</p><form class="form" method="post" action="?view=body&section=register&action=measurement"><label>Data<input name="measured_on" type="date" value="{esc(form_data.get("measured_on", date.today().isoformat()))}" required></label>{form_fields}<label class="full">Observações<textarea name="notes" maxlength="1000">{esc(form_data.get("notes", ""))}</textarea></label><div><button class="btn">Salvar avaliação</button></div></form><p class="help">Meça sem apertar a fita e mantenha os mesmos pontos. Cintura: ponto médio entre a última costela e a crista ilíaca. Abdômen: altura do umbigo. Quadril: maior circunferência dos glúteos. Coxas: mesma altura nas duas pernas.</p></article>')
        else:
            records = []
            for item in measurements:
                metrics = "".join(f'<div class="metric"><small>{label}</small><strong>{fmt(item.get(key),unit)}</strong></div>' for key,label,unit in [("weight_kg","Peso","kg"),("bust_cm","Busto","cm"),("waist_cm","Cintura","cm"),("abdomen_cm","Abdômen","cm"),("hips_cm","Quadril","cm"),("thigh_right_cm","Coxa direita","cm"),("thigh_left_cm","Coxa esquerda","cm"),("shoulders_cm","Ombros","cm"),("waist_hip_ratio","RCQ","")] if item.get(key) is not None)
                note_html = f'<p class="help">{esc(item["notes"])}</p>' if item["notes"] else ""
                records.append(f'<div class="record"><p class="record-title">Avaliação · {esc(item["measured_on"])}</p><div class="metric-grid">{metrics}</div>{note_html}</div>')
            records_html = "".join(records) if records else '<p class="empty">Nenhuma avaliação registrada ainda.</p>'
            parts.append(f'{subnav}<article class="card"><p class="eyebrow">MEU CORPO</p><h2>Histórico de avaliações</h2>{records_html}<a class="btn secondary" href="?view=body&section=register">Nova avaliação</a></article>')

    else:
        section = section if section in ("routine", "plan", "history") else "plan"
        subnav = nav_links([("routine", "Rotina", "?view=workouts&section=routine"), ("plan", "Planejar", "?view=workouts&section=plan"), ("history", "Histórico", "?view=workouts&section=history")], section, "Seção Treinos", True)
        if section == "routine":
            selected_days = form_data.get("days", prefs["days"])
            selected_days = [int(d) for d in selected_days if str(d).isdigit() and 0 <= int(d) <= 6]
            day_checks = "".join(f'<label><input type="checkbox" name="days" value="{day}" {"checked" if day in selected_days else ""}>{name}</label>' for day,name in enumerate(["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"]))
            selected_frequency = form_data.get("sessions_per_week", prefs["sessions_per_week"])
            frequency_options = "".join(f'<option value="{n}" {"selected" if str(selected_frequency) == str(n) else ""}>{n}</option>' for n in range(1, 8))
            parts.append(f'{subnav}<article class="card"><p class="eyebrow">ROTINA</p><h2>Preferências semanais</h2><form class="form" method="post" action="?view=workouts&section=routine&action=schedule"><label>Treinos por semana<select name="sessions_per_week">{frequency_options}</select></label><label>Horário preferido<input name="preferred_time" type="time" value="{esc(form_data.get("preferred_time", prefs["preferred_time"]))}"></label><div class="days full">{day_checks}</div><div><button class="btn secondary">Salvar rotina</button></div></form><p class="help">Escolher dias não cria sessões nem envia notificações nesta versão.</p></article>')
        elif section == "plan":
            parts.append(f'<article class="card"><p class="eyebrow">PLANEJAMENTO</p><h2>Adicionar sessão</h2><form class="form" method="post" action="?view=workouts&section=plan&action=session"><label>Data<input name="scheduled_for" type="date" value="{esc(form_data.get("scheduled_for", date.today().isoformat()))}" required></label><label>Nome do treino<input name="title" maxlength="100" required placeholder="Ex.: Treino A" value="{esc(form_data.get("title", ""))}"></label><label class="full">Observações<textarea name="notes" maxlength="1000">{esc(form_data.get("notes", ""))}</textarea></label><div><button class="btn">Adicionar sessão</button></div></form></article>')
        else:
            sessions_html = []
            for session in sessions:
                sets = store.sets(session["id"])
                set_html = "".join(f'<div class="set">{esc(s["exercise_name"])} · série {s["set_number"]}: {s["reps"]} rep. · {fmt(s["resistance"],s["resistance_unit"])} · RPE {fmt(s["rpe"])}</div>' for s in sets)
                status_label = {"planned":"Planejado","completed":"Concluído","skipped":"Não realizado","rescheduled":"Remarcado"}.get(session["status"],session["status"])
                set_data = form_data if str(form_data.get("session_id", "")) == str(session["id"]) else {}
                selected_unit = set_data.get("resistance_unit", "kg")
                unit_options = "".join(f'<option value="{unit}" {"selected" if unit == selected_unit else ""}>{unit}</option>' for unit in sorted(UNITS))
                sessions_html.append(f'<div class="record"><p class="record-title">{esc(session["title"])}</p><p class="record-meta">{esc(session["scheduled_for"])} · <span class="pill">{status_label}</span></p>{set_html}<form class="actions" method="post" action="?view=workouts&section=history&action=status"><input type="hidden" name="session_id" value="{session["id"]}"><button class="btn small secondary" name="status" value="completed">Concluir</button><button class="btn small secondary" name="status" value="skipped">Não realizado</button><button class="btn small secondary" name="status" value="planned">Reabrir</button></form><form class="form set-form" method="post" action="?view=workouts&section=history&action=set"><input type="hidden" name="session_id" value="{session["id"]}"><label>Exercício<input name="exercise_name" maxlength="100" required value="{esc(set_data.get("exercise_name", ""))}"></label><label>Série nº<input name="set_number" type="number" min="1" max="100" value="{esc(set_data.get("set_number", "1"))}" required></label><label>Repetições<input name="reps" type="number" min="0" max="1000" value="{esc(set_data.get("reps", ""))}" required></label><label>Carga / resistência<input name="resistance" type="number" min="0" max="1000" step="0.1" value="{esc(set_data.get("resistance", ""))}"></label><label>Unidade<select name="resistance_unit">{unit_options}</select></label><label>RPE 0–10<input name="rpe" type="number" min="0" max="10" step="0.5" value="{esc(set_data.get("rpe", ""))}"></label><div><button class="btn secondary">Registrar série</button></div></form></div>')
            sessions_list = "".join(sessions_html) if sessions_html else '<p class="empty">Nenhuma sessão registrada ainda.</p>'
            parts.append(f'{subnav}<article class="card"><p class="eyebrow">HISTÓRICO</p><h2>Suas sessões</h2>{sessions_list}<a class="btn secondary" href="?view=workouts&section=plan">Planejar sessão</a></article>')

    page = f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Minha Evolução</title>
<style>{CSS}</style>
</head>
<body><div class="shell">
<header><span class="flower" aria-hidden="true">✿</span><div><p class="eyebrow">SEU ESPAÇO PESSOAL</p><h1>Minha Evolução</h1></div></header>
{nav}
<main>{"".join(parts)}</main>
<footer class="footer">Dados armazenados no seu Home Assistant · {VERSION}</footer>
</div></body></html>"""
    if csrf_token:
        hidden = f'<input type="hidden" name="_csrf" value="{esc(csrf_token)}">'
        page = re.sub(r'(<form\b[^>]*\bmethod="post"[^>]*>)', lambda match: match.group(1) + hidden, page)
    return page

def normalize_peer_address(value):
    if not isinstance(value, str):
        return ""
    address = value.lower().split("%", 1)[0]
    if address.startswith("::ffff:"):
        address = address[7:]
    return address


def get_ingress_base_path(value):
    if not isinstance(value, str):
        return None
    candidate = value.strip().rstrip("/")
    if not candidate.startswith(INGRESS_PREFIX):
        return None
    token = candidate[len(INGRESS_PREFIX):]
    if token in ("", ".", "..") or not re.fullmatch(r"[A-Za-z0-9._~=-]{1,512}", token):
        return None
    return candidate


def strip_ingress_path(pathname, base_path):
    if not isinstance(pathname, str) or not isinstance(base_path, str) or not base_path:
        return None
    if pathname == base_path or pathname == base_path + "/":
        return "/"
    if pathname.startswith(base_path + "/"):
        return pathname[len(base_path):] or "/"
    if pathname.startswith(INGRESS_PREFIX):
        return None
    if pathname.startswith("/") and not pathname.startswith("//"):
        return pathname
    return None


class Handler(BaseHTTPRequestHandler):
    store = None
    allow_localhost = False
    csrf_token = ""

    def ingress_base(self):
        ip = normalize_peer_address(self.client_address[0])
        if ip == PROXY_IP:
            values = self.headers.get_all("X-Ingress-Path") or []
            if len(values) != 1:
                return None
            return get_ingress_base_path(values[0])
        if self.allow_localhost and ip in ("127.0.0.1", "::1"):
            return ""
        return None

    def route_path(self):
        base = self.ingress_base()
        if base is None:
            return None
        raw_path = urlparse(self.path).path
        if base == "":
            return raw_path if raw_path.startswith("/") and not raw_path.startswith("//") else None
        return strip_ingress_path(raw_path, base)

    def allowed(self):
        return self.ingress_base() is not None

    def same_origin(self):
        host = self.headers.get("Host", "").strip()
        candidate = self.headers.get("Origin") or self.headers.get("Referer")
        if not host or not candidate:
            return False
        try:
            parsed = urlparse(candidate)
            return parsed.scheme in ("http", "https") and parsed.netloc.lower() == host.lower() and parsed.username is None and parsed.password is None
        except ValueError:
            return False

    def api_write_allowed(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return False
        if self.headers.get("Origin") or self.headers.get("Referer"):
            return self.same_origin()
        return self.headers.get("Sec-Fetch-Site", "").lower() != "cross-site"

    def log_message(self, fmt, *args):
        path = self.route_path()
        safe_path = path if path is not None else "<rejected>"
        print(f"{normalize_peer_address(self.client_address[0])} {self.command} {safe_path}", flush=True)

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, body):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'self'; frame-ancestors 'self'")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(400, "invalid_body", "Content-Length inválido.")
        if length <= 0 or length > MAX_BODY:
            raise ApiError(413 if length > MAX_BODY else 400, "invalid_body", "Corpo ausente ou acima de 64 KiB.")
        raw = self.rfile.read(length)
        if "application/json" in self.headers.get("Content-Type", ""):
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                raise ApiError(400, "invalid_json", "JSON inválido.")
            if not isinstance(data, dict):
                raise ApiError(400, "invalid_json", "O corpo deve ser um objeto JSON.")
            return data
        try:
            form = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError:
            raise ApiError(400, "invalid_body", "Formulário deve usar UTF-8.")
        return {key: values[-1] for key, values in form.items()} | {"days": form.get("days", [])}

    def dispatch_api(self, method, path, data=None):
        if method == "GET" and path == "/api/v1/health":
            return 200, {"status": "ok", "version": VERSION}
        if method == "GET" and path == "/api/v1/dashboard":
            return 200, self.store.dashboard()
        if path == "/api/v1/profile":
            if method == "GET": return 200, self.store.profile()
            if method == "PUT": return 200, self.store.save_profile(data)
        if path == "/api/v1/measurements":
            if method == "GET": return 200, {"items": self.store.measurements()}
            if method == "POST": return 201, self.store.add_measurement(data)
        if path == "/api/v1/workouts":
            if method == "GET": return 200, {"items": self.store.sessions()}
            if method == "POST": return 201, self.store.add_session(data)
        if path == "/api/v1/training-preferences":
            if method == "GET": return 200, self.store.preferences()
            if method == "PUT": return 200, self.store.save_preferences(data)
        match = re.fullmatch(r"/api/v1/workouts/(\d+)", path)
        if match and method == "PATCH": return 200, self.store.update_session(int(match.group(1)), data)
        match = re.fullmatch(r"/api/v1/workouts/(\d+)/sets", path)
        if match:
            sid = int(match.group(1))
            if method == "GET": return 200, {"items": self.store.sets(sid)}
            if method == "POST": return 201, self.store.add_set(sid, data)
        raise ApiError(404, "not_found", "Rota não encontrada.")

    def do_GET(self):
        path = self.route_path()
        if path is None:
            return self.send_json(403, {"error":{"code":"forbidden","message":"Acesso permitido somente pelo Ingress válido."}})
        if path.startswith("/api/"):
            try:
                status, data = self.dispatch_api("GET", path)
                return self.send_json(status, data)
            except ApiError as exc:
                return self.send_json(exc.status, {"error":{"code":exc.code,"message":exc.message}})
            except sqlite3.Error:
                return self.send_json(500, {"error":{"code":"storage_error","message":"Não foi possível consultar os dados."}})
            except Exception:
                return self.send_json(500, {"error":{"code":"internal_error","message":"Falha interna ao consultar os dados."}})
        query = parse_qs(urlparse(self.path).query)
        view = query.get("view", ["home"])[0]
        if view not in ("home", "body", "workouts"): view = "home"
        notice = query.get("saved", [""])[0]
        section = query.get("section", [""])[0]
        return self.send_html(render_page(self.store, view, notice, section, csrf_token=self.csrf_token))

    def do_POST(self):
        base = self.ingress_base()
        path = self.route_path()
        if path is None:
            return self.send_json(403, {"error":{"code":"forbidden","message":"Acesso permitido somente pelo Ingress válido."}})
        parsed = urlparse(self.path)
        if path.startswith("/api/"):
            if not self.api_write_allowed():
                return self.send_json(403, {"error":{"code":"forbidden","message":"Escritas da API exigem JSON e origem confiável."}})
            try:
                status, data = self.dispatch_api("POST", path, self.body())
                return self.send_json(status, data)
            except ApiError as exc:
                return self.send_json(exc.status, {"error":{"code":exc.code,"message":exc.message}})
            except sqlite3.Error:
                return self.send_json(500, {"error":{"code":"storage_error","message":"Não foi possível salvar os dados."}})
            except Exception:
                return self.send_json(500, {"error":{"code":"internal_error","message":"Falha interna ao salvar os dados."}})
        query = parse_qs(parsed.query)
        view = query.get("view", ["home"])[0]
        action = query.get("action", [""])[0]
        data = {}
        try:
            data = self.body()
            submitted = data.pop("_csrf", "")
            if not isinstance(submitted, str) or len(submitted) > 256 or not hmac.compare_digest(submitted, self.csrf_token):
                return self.send_json(403, {"error":{"code":"forbidden","message":"Sessão do formulário inválida. Reabra a página e tente novamente."}})
            if action == "profile": self.store.save_profile(data)
            elif action == "measurement": self.store.add_measurement(data)
            elif action == "schedule":
                try:
                    data["days"] = [int(day) for day in data.get("days", [])]
                except (ValueError, TypeError):
                    raise ApiError(400, "invalid_field", "Dias da semana inválidos.")
                self.store.save_preferences(data)
            elif action == "session": self.store.add_session(data)
            elif action == "status": self.store.update_session(integer(data.get("session_id"), "session_id", 1, 2147483647), data)
            elif action == "set": self.store.add_set(integer(data.get("session_id"), "session_id", 1, 2147483647), data)
            else: raise ApiError(404, "not_found", "Ação não encontrada.")
            section = {"measurement": "register", "schedule": "routine", "session": "plan", "status": "history", "set": "history"}.get(action)
            target = {"view": view, "saved": "Registro salvo."}
            if section:
                target["section"] = section
            location = (base or "") + "/?" + urlencode(target)
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except ApiError as exc:
            section = query.get("section", [""])[0]
            return self.send_html(render_page(self.store, view, f"Erro: {exc.message}", section, data, csrf_token=self.csrf_token))
        except (ValueError, TypeError):
            section = query.get("section", [""])[0]
            return self.send_html(render_page(self.store, view, "Erro: valor de formulário inválido.", section, data, csrf_token=self.csrf_token))
        except sqlite3.Error:
            section = query.get("section", [""])[0]
            return self.send_html(render_page(self.store, view, "Erro: não foi possível salvar os dados.", section, data, csrf_token=self.csrf_token))

    def do_PUT(self): self._api_write("PUT")
    def do_PATCH(self): self._api_write("PATCH")

    def _api_write(self, method):
        path = self.route_path()
        if path is None:
            return self.send_json(403, {"error":{"code":"forbidden","message":"Acesso permitido somente pelo Ingress válido."}})
        if not self.api_write_allowed():
            return self.send_json(403, {"error":{"code":"forbidden","message":"Escritas da API exigem JSON e origem confiável."}})
        try:
            status, data = self.dispatch_api(method, path, self.body())
            self.send_json(status, data)
        except ApiError as exc:
            self.send_json(exc.status, {"error":{"code":exc.code,"message":exc.message}})
        except sqlite3.Error:
            self.send_json(500, {"error":{"code":"storage_error","message":"Não foi possível salvar os dados."}})
        except Exception:
            self.send_json(500, {"error":{"code":"internal_error","message":"Falha interna ao salvar os dados."}})



def make_handler(store, allow_localhost=False):
    class BoundHandler(Handler): pass
    BoundHandler.store, BoundHandler.allow_localhost = store, allow_localhost
    BoundHandler.csrf_token = secrets.token_urlsafe(32)
    return BoundHandler


def drop_privileges():
    if os.geteuid() != 0:
        return
    try:
        account = pwd.getpwnam("minhaevolucao")
    except KeyError as exc:
        raise RuntimeError("Usuário de runtime não encontrado.") from exc
    data_dir = DB_PATH.parent
    if data_dir.is_symlink():
        raise RuntimeError("Diretório de dados não pode ser link simbólico.")
    data_dir.mkdir(parents=True, exist_ok=True)
    if DB_PATH.is_symlink() or (DB_PATH.exists() and not DB_PATH.is_file()):
        raise RuntimeError("Arquivo de banco de dados inválido.")
    os.chown(data_dir, account.pw_uid, account.pw_gid)
    os.chmod(data_dir, 0o700)
    if DB_PATH.exists():
        os.chown(DB_PATH, account.pw_uid, account.pw_gid)
        os.chmod(DB_PATH, 0o600)
    os.setgroups([])
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)


def main():
    drop_privileges()
    store = Store(DB_PATH)
    handler = make_handler(store, os.environ.get("ALLOW_LOCALHOST", "false").lower() == "true")
    server = ThreadingHTTPServer(("0.0.0.0", PORT), handler)
    print(f"Minha Evolução {VERSION} listening on {PORT}", flush=True)
    try: server.serve_forever()
    finally: server.server_close()

if __name__ == "__main__":
    main()
