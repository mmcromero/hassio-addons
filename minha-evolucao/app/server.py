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

if __package__:
    from . import personal, coach, portal
else:
    import personal
    import coach
    import portal
from contextlib import contextmanager
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

VERSION = "0.3.0"
PORT = int(os.environ.get("PORT", "8099"))
DB_PATH = Path(os.environ.get("MINHA_EVOLUCAO_DB", str(Path(os.environ.get("MINHA_EVOLUCAO_DATA_DIR", "/data")) / "minha-evolucao.db")))
PROXY_IP = "172.30.32.2"
INGRESS_PREFIX = "/api/hassio_ingress/"
MAX_BODY = 64 * 1024
MAX_PHOTO_BODY = 4 * 1024 * 1024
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



# Biblioteca inicial de movimentos. Não define carga individual; requer avaliação
# de lesões, limitações e condicionamento antes de prescrição personalizada.
CURVAS_PLANS = {
    "A": {
        "title": "Glúteos e força",
        "focus": "Projeção dos glúteos",
        "exercises": [
            ("Elevação pélvica", "10–12", "Eleve o quadril sem arquear a lombar; desça com controle."),
            ("Agachamento com apoio", "10–12", "Mantenha os pés estáveis e use uma cadeira se necessário."),
            ("Ponte de glúteos", "12–15", "Contraia os glúteos no alto, sem forçar as costas."),
            ("Abdução de quadril com elástico", "12–15", "Afaste as pernas lentamente; mantenha o tronco estável."),
        ],
    },
    "B": {
        "title": "Quadril e estabilidade",
        "focus": "Contorno lateral dos quadris",
        "exercises": [
            ("Passos laterais com elástico", "10–12", "Dê passos curtos e mantenha os joelhos alinhados."),
            ("Abdução em pé com apoio", "12–15", "Segure um apoio firme e mova a perna sem inclinar o tronco."),
            ("Extensão de quadril em quatro apoios", "10–12", "Empurre o pé para trás sem exagerar a curvatura lombar."),
            ("Sentar e levantar da cadeira", "10–12", "Controle a descida, com peso distribuído nos pés."),
        ],
    },
    "C": {
        "title": "Coxas e glúteos",
        "focus": "Força e proporção",
        "exercises": [
            ("Agachamento sumô com apoio", "10–12", "Abra os pés de forma confortável; não force a amplitude."),
            ("Elevação pélvica", "10–12", "Mantenha o abdômen estável e concentre a força nos glúteos."),
            ("Passada para trás com apoio", "8–10", "Faça uma passada curta e segura, com apoio ao lado."),
            ("Abdução de quadril com elástico", "12–15", "Mova devagar, sem prender a respiração."),
        ],
    },
}


def guided_key(session):
    match = re.match(r"^Curvas ([ABC]) [|] ", session["title"])
    return match.group(1) if match else None


def program_phase(sessions):
    guided = [session for session in sessions if guided_key(session)]
    if not guided:
        return 1, 1, 2
    first = min(date.fromisoformat(item["scheduled_for"]) for item in guided)
    day = max(1, (date.today() - first).days + 1)
    phase = 1 if day <= 30 else 2 if day <= 60 else 3
    series = 2 if phase == 1 else 3
    return day, phase, series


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
        personal.initialize(self)
        portal.initialize(self)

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


    def start_guided_session(self, plan_key):
        if plan_key not in CURVAS_PLANS:
            raise ApiError(400, "invalid_plan", "Escolha um dos treinos A, B ou C.")
        title = f"Curvas {plan_key} | {CURVAS_PLANS[plan_key]['title']}"
        today = date.today().isoformat()
        with self.db() as con:
            existing = con.execute(
                "SELECT * FROM workout_sessions WHERE title=? AND scheduled_for=? AND status='planned' ORDER BY id DESC LIMIT 1",
                (title, today)
            ).fetchone()
            if existing:
                return dict(existing)
            stamp = now_utc()
            cur = con.execute(
                "INSERT INTO workout_sessions(scheduled_for,title,status,completed_at,notes,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (today, title, "planned", None, "", stamp, stamp)
            )
            return dict(con.execute("SELECT * FROM workout_sessions WHERE id=?", (cur.lastrowid,)).fetchone())

    def add_guided_set(self, session_id, exercise_index, data):
        with self.db() as con:
            row = con.execute("SELECT * FROM workout_sessions WHERE id=?", (session_id,)).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Sessão não encontrada.")
            session = dict(row)
            key = guided_key(session)
            if key is None or session["status"] != "planned":
                raise ApiError(409, "invalid_session", "A sessão não está disponível para registro.")
            exercises = CURVAS_PLANS[key]["exercises"]
            if exercise_index < 0 or exercise_index >= len(exercises):
                raise ApiError(400, "invalid_exercise", "Exercício não pertence ao treino.")
            name = exercises[exercise_index][0]
            next_number = con.execute(
                "SELECT COALESCE(MAX(set_number),0)+1 FROM workout_sets WHERE session_id=? AND exercise_name=?",
                (session_id, name)
            ).fetchone()[0]
            _, _, target = program_phase(self.sessions())
            if next_number > target:
                raise ApiError(409, "complete_exercise", "Todas as séries desta etapa já foram registradas.")
        payload = dict(data)
        payload["exercise_name"] = name
        payload["set_number"] = next_number
        return self.add_set(session_id, payload)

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
/* ============================================================
   Sissy Me — identidade "01 · Princesa submissa" (adulta, delicada)
   Rosa véu #FFF0F6 · rosa renda #FFD9E9 · rosa batom #FF4F9A
   Magenta #A4135C · lilás cetim #E9DEF7 · vinho #77204B
   Dourado #C9A24B (conquistas e ritual da gaiolinha)
   Fontes só do sistema (app offline no Home Assistant).
   ============================================================ */
:root{
  color-scheme:light;
  --veu:#FFF0F6; --renda:#FFD9E9; --batom:#FF4F9A; --magenta:#A4135C;
  --lilas:#E9DEF7; --vinho:#77204B; --dourado:#C9A24B;
  --ink:#77204B; --muted:#9A5B7C; --brand:#A4135C; --soft:#FFD9E9;
  --surface:#FFF9FC; --line:#F6C9DD; --bg:#FFF0F6;
  --serif:Georgia,'Iowan Old Style','Palatino Linotype','Book Antiqua',serif;
  --sans:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
  font-family:var(--sans);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{
  margin:0;min-width:320px;color:var(--vinho);
  background:
    radial-gradient(560px 320px at 110% -60px,#FFD9E9 0%,transparent 62%),
    radial-gradient(480px 300px at -120px 240px,#E9DEF7 0%,transparent 60%),
    radial-gradient(420px 260px at 115% 72%,#FFE3EF 0%,transparent 62%),
    linear-gradient(180deg,#FFF0F6 0%,#FFEAF3 46%,#F7EAF8 100%);
  background-attachment:fixed;
}
.shell{width:min(100% - 28px,960px);margin:auto;padding:20px 0 36px;display:flex;flex-direction:column;min-height:100dvh;padding-bottom:calc(118px + env(safe-area-inset-bottom))}
.shell>header{order:0}
.shell>main{order:1;flex:1;min-width:0}
.shell>.footer{order:3}

/* Cabeçalho com símbolo laço + coração + coroa */
header.app-header{display:flex;align-items:center;gap:14px;margin:6px 2px 18px}
.brand-mark{width:58px;height:58px;flex:0 0 auto;border-radius:50%;display:grid;place-items:center;
  background:radial-gradient(circle at 32% 28%,#FFF9FC,#FFD9E9 68%,#FFB9D6);
  border:2px solid #FFB9D6;box-shadow:0 8px 22px #FF4F9A38,inset 0 0 0 3px #FFF0F6}
.brand-mark svg{width:42px;height:42px;display:block}
header.app-header h1{font-family:var(--serif);font-size:31px;font-weight:700;letter-spacing:.01em;margin:0;color:var(--vinho);line-height:1.05}
header.app-header .eyebrow{color:var(--magenta)}
.flower{display:none}
h1{font-size:25px;margin:0}
h2{font-family:var(--serif);font-size:25px;line-height:1.18;margin:0 0 8px;color:var(--vinho)}
h3{font-family:var(--serif);font-size:19px;margin:0 0 12px;color:var(--vinho)}
h4{font-family:var(--serif);font-size:16px;margin:18px 0 8px;color:var(--magenta)}
.eyebrow{font-size:10px;letter-spacing:.18em;color:var(--magenta);font-weight:800;margin:0 0 6px;text-transform:uppercase}
.muted,.help{color:var(--muted);font-size:13.5px;line-height:1.55}
.help{font-size:12.5px}

/* Navegação inferior em cápsula flutuante */
.shell>.nav{order:2;position:fixed;z-index:50;left:50%;transform:translateX(-50%);
  bottom:calc(12px + env(safe-area-inset-bottom));width:min(calc(100% - 24px),560px);
  display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:3px;padding:6px;
  border-radius:999px;background:#FFF9FCF2;border:1.5px solid #FFC7DE;
  box-shadow:0 14px 34px #A4135C33,0 3px 10px #FF4F9A26;backdrop-filter:blur(8px)}
.shell>.nav a{min-height:52px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;
  border-radius:999px;color:var(--muted);font-size:11px;font-weight:750;text-decoration:none;padding:5px 2px;min-width:0}
.shell>.nav a svg{width:20px;height:20px;display:block}
.shell>.nav a.active{background:linear-gradient(135deg,var(--batom),#D81B74 58%,var(--magenta));color:#FFF;box-shadow:0 6px 16px #FF4F9A55}
.nav{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;padding:5px;border:1.5px solid var(--line);border-radius:999px;background:#FFF9FC;margin-bottom:16px}
.nav a{min-height:44px;display:grid;place-items:center;border-radius:999px;color:var(--muted);font-size:13px;font-weight:750;text-decoration:none;padding:6px 8px;text-align:center}
.nav a.active{background:linear-gradient(135deg,var(--batom),var(--magenta));color:#FFF}
.nav.subnav{position:static;grid-template-columns:repeat(auto-fit,minmax(96px,1fr));box-shadow:0 6px 18px #FF4F9A1F}

/* Janelinhas arredondadas com sombra rosada */
.hero,.card,.plan-card,.exercise-card{
  background:linear-gradient(165deg,#FFFDFE,#FFF4F9 70%,#FFEAF3);
  border:1.5px solid #FFC7DE;border-radius:28px;padding:21px;margin-bottom:15px;
  box-shadow:0 14px 32px #FF4F9A1F,0 3px 10px #A4135C14}
.hero{position:relative;overflow:hidden;
  background:radial-gradient(340px 200px at 108% -40px,#FFD9E9,transparent 65%),
             linear-gradient(135deg,#FFF9FC,#FFE0EE 58%,#EFE3FA);
  display:flex;justify-content:space-between;gap:12px;align-items:center}
.hero::after{content:"";position:absolute;inset:auto -30px -52px auto;width:150px;height:150px;border-radius:50%;
  border:14px solid #FFD9E966;pointer-events:none}
.hero h2{max-width:560px;font-size:28px}
.hero p:last-child{margin-bottom:0}
.hero-mark{flex:0 0 auto;width:86px;height:86px;display:grid;place-items:center}
.hero-mark svg{width:86px;height:86px;display:block}
.portal-hero h2{font-size:31px}
.grid{display:grid;grid-template-columns:1fr;gap:0}

/* Botões cápsula rosa batom */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:48px;padding:11px 20px;border:0;border-radius:999px;
  background:linear-gradient(135deg,var(--batom),#D81B74 58%,var(--magenta));color:#FFF;
  font-size:14px;font-weight:800;text-decoration:none;cursor:pointer;
  box-shadow:0 9px 20px #FF4F9A47,inset 0 1px 0 #FFFFFF55;font-family:var(--sans)}
.btn:active{transform:translateY(1px)}
.btn.secondary{background:#FFE0EE;color:var(--magenta);box-shadow:inset 0 0 0 1.5px #FFB9D6}
.btn.small{min-height:44px;padding:8px 15px;font-size:12.5px}
.btn.block{display:flex;width:100%}
.actions{display:flex;flex-wrap:wrap;gap:8px}
.extra-link{display:flex;flex-wrap:wrap;gap:10px;margin:4px 0 26px}
.extra-link a,.back-link{display:inline-flex;align-items:center;min-height:44px;padding:8px 16px;border-radius:999px;
  background:#FFF9FC;border:1.5px solid #FFC7DE;font-size:13px;font-weight:800;color:var(--magenta);text-decoration:none}
.back-link{margin-bottom:12px}

/* Formulários */
.form{display:grid;grid-template-columns:1fr;gap:13px}
label{display:grid;gap:6px;font-size:13px;font-weight:700;color:var(--vinho)}
input,select,textarea{width:100%;min-height:48px;border:1.5px solid #F2B8D2;border-radius:16px;padding:11px 14px;
  background:#FFFDFE;color:var(--vinho);font:inherit;font-size:15px}
textarea{min-height:76px;border-radius:18px}
input[type=file]{padding:9px 12px;font-size:13px}
input:focus-visible,select:focus-visible,textarea:focus-visible,a:focus-visible,button:focus-visible,summary:focus-visible{
  outline:3px solid #FF4F9A88;outline-offset:2px}
.full{grid-column:1/-1}
.days{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}
.days label{display:flex;align-items:center;justify-content:center;gap:5px;min-height:44px;border:1.5px solid var(--line);border-radius:999px;background:#FFF4F9;cursor:pointer}
.days input{width:16px;min-height:16px;accent-color:var(--magenta)}
.days label:has(input:checked){background:var(--renda);border-color:var(--batom);color:var(--magenta)}

/* Métricas, registros, pills/chips */
.metric-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;margin-bottom:12px}
.metric{padding:12px 13px;border-radius:18px;background:linear-gradient(150deg,#FFF0F6,#FFE0EE);border:1px solid #FFC7DE}
.metric small{display:block;color:var(--muted);font-size:10px;letter-spacing:.08em;text-transform:uppercase;font-weight:800}
.metric strong{font-size:16px;color:var(--vinho)}
.record{border-top:1.5px dashed #F6C9DD;padding:14px 0}
.record:first-child{border-top:0}
.record-title{font-weight:800;margin:0 0 4px;color:var(--vinho)}
.record-meta{font-size:12px;color:var(--muted);margin:0 0 9px}
.pill{display:inline-flex;align-items:center;border-radius:999px;padding:5px 11px;background:var(--lilas);color:#5E3A8C;font-size:11px;font-weight:800;white-space:nowrap}
.pill.pts-pill{background:#FFF3D6;color:#7A5A12;box-shadow:inset 0 0 0 1px #E7C877}
.empty{color:var(--muted);font-size:13.5px;line-height:1.55;background:#FFF4F9;border:1.5px dashed #F2B8D2;border-radius:18px;padding:14px}
.notice{padding:13px 16px;border-radius:20px;background:#EAF7EE;color:#1E6B45;margin-bottom:15px;font-size:13.5px;font-weight:700;
  border:1.5px solid #BFE6CC;box-shadow:0 8px 20px #2E9E5B1A}
.notice.error{background:#FFE9EE;color:#9C1C40;border-color:#FFB9C9}
.footer{text-align:center;color:var(--muted);font-size:11px;padding:16px 10px 6px}
.set{padding:9px 12px;background:#FFF0F6;border:1px solid #FFC7DE;border-radius:14px;font-size:12.5px;margin:6px 0}
.set-form{padding:14px 0 4px;border-top:1.5px dashed #F6C9DD;margin-top:12px}

/* Hoje / Portal da Princesinha */
.level-card{background:linear-gradient(150deg,#FFF9FC,#F1E7FB 75%);border-color:#DCCBF2}
.level-card h3{color:#5E3A8C}
.cage-card{position:relative;overflow:hidden;border:2px solid var(--dourado);
  background:radial-gradient(320px 190px at 108% -50px,#FFE9B8,transparent 62%),
             linear-gradient(160deg,#FFFDF4,#FFF3F8 72%);
  box-shadow:0 16px 36px #C9A24B33,0 3px 10px #A4135C14}
.cage-card h3{font-size:22px}
.cage-crown{display:inline-grid;place-items:center;width:40px;height:40px;vertical-align:-11px;margin-right:8px;border-radius:50%;
  background:radial-gradient(circle at 35% 30%,#FFF6D8,#F3D98B);border:1.5px solid var(--dourado)}
.cage-crown svg{width:26px;height:26px;display:block}
.cage-options{display:grid;gap:9px;grid-template-columns:repeat(2,minmax(0,1fr));margin:14px 0}
.cage-option{margin:0}
.cage-options .btn{width:100%;min-height:54px;text-align:center;line-height:1.3;padding:10px 12px}
.cage-options .btn[aria-pressed="true"]{background:linear-gradient(135deg,#E3BC5E,var(--dourado) 60%,#9A7A2A);color:#FFFDF4;
  box-shadow:0 9px 20px #C9A24B55,inset 0 1px 0 #FFFFFF66}
.streak-badge{display:inline-flex;align-items:center;gap:7px;border-radius:999px;padding:8px 14px;margin:4px 0 10px;
  background:#FFF3D6;color:#7A5A12;font-weight:800;font-size:13px;box-shadow:inset 0 0 0 1.5px #E7C877}
.task{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 14px;margin:0 0 9px;
  border:1.5px solid #FFC7DE;border-radius:20px;background:#FFFDFE}
.task.done{background:linear-gradient(150deg,#F0FAF2,#E4F5EA);border-color:#BFE6CC}
.task-label{display:flex;flex-wrap:wrap;align-items:center;gap:7px;font-size:14px;font-weight:700;color:var(--vinho);min-width:0}
.task-state{font-size:11.5px;font-weight:800;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.task.done .task-state{color:#1E6B45}
.task .btn{flex:0 0 auto}
.challenge{font-family:var(--serif);font-style:italic;font-size:16px;line-height:1.5;color:var(--magenta);
  background:linear-gradient(150deg,#FFF0F6,#EFE3FA);border:1.5px dashed #E3A8CC;border-radius:20px;padding:15px 17px;margin:0 0 11px}
.doors{display:grid;gap:12px;grid-template-columns:1fr;margin-bottom:15px}
.door{margin-bottom:0;border-radius:110px 110px 26px 26px;padding:34px 22px 20px;text-align:center;position:relative}
.door::before{content:"";position:absolute;top:14px;left:50%;transform:translateX(-50%);width:13px;height:13px;border-radius:50%;
  background:radial-gradient(circle at 35% 30%,#FFF6D8,var(--dourado));box-shadow:0 2px 6px #C9A24B66}
.door h4{margin-top:6px;font-size:17px}
.door-open{border-color:var(--dourado);background:radial-gradient(260px 150px at 50% -40px,#FFE9B8,transparent 65%),linear-gradient(165deg,#FFFDF4,#FFF0F6)}
.door-closed{background:linear-gradient(165deg,#FBF3FA,#F1E7FB);border-color:#DCCBF2;color:#6B5583}
.door-closed h4{color:#5E3A8C}
.nutrition-card{background:linear-gradient(150deg,#FFF9FC,#E9DEF7 80%);border-color:#DCCBF2}
.album-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(128px,1fr));gap:11px;margin-top:12px}
.album-item{border:1.5px solid #E7C877;border-radius:20px;padding:9px;background:#FFFDF4;margin:0;text-align:center}
.album-photo{width:100%;aspect-ratio:1;object-fit:cover;border-radius:14px;filter:blur(14px);transition:filter .25s}
.album-item:focus-within .album-photo,.album-item:hover .album-photo{filter:none}
.album-item figcaption{font-size:12px;color:var(--muted);margin:7px 0}
.album-item .btn{width:100%}

/* Treinar */
.plan-grid{display:grid;gap:0;grid-template-columns:1fr}
.plan-top,.exercise-heading,.progress-meta{display:flex;justify-content:space-between;align-items:center;gap:10px}
.plan-card h3{font-size:21px;margin:13px 0 6px}
.plan-letter,.exercise-counter{display:inline-grid;place-items:center;width:46px;height:46px;flex:0 0 auto;
  background:radial-gradient(circle at 32% 28%,#FFF9FC,var(--renda));color:var(--magenta);
  border:1.5px solid #FFB9D6;border-radius:50%;font-family:var(--serif);font-weight:800;font-size:20px}
.section-heading{padding:8px 4px 14px}.section-heading h2{margin:0}
.stats-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin-bottom:15px}
.stats-strip>div{padding:15px 10px;background:linear-gradient(155deg,#FFFDFE,#FFEAF3);border:1.5px solid #FFC7DE;border-radius:22px;text-align:center}
.stats-strip strong{display:block;font-family:var(--serif);font-size:16px;line-height:1.3;color:var(--vinho)}
.stats-strip small{display:block;font-size:10px;color:var(--muted);margin-top:5px;letter-spacing:.05em;text-transform:uppercase;font-weight:750}
.compact{padding:18px}
.resume-link{display:flex;justify-content:space-between;gap:10px;align-items:center;padding:13px 4px;color:var(--magenta);text-decoration:none;border-top:1.5px dashed #F6C9DD;min-height:48px}
.resume-link span{font-size:12px;font-weight:800;white-space:nowrap}
.active-header{padding:6px 4px 20px}
.active-header h2{font-size:29px;margin:8px 0}
.progress-meta{font-size:12.5px;margin-top:17px;color:var(--muted)}
.progress-track{height:13px;border-radius:999px;background:var(--renda);overflow:hidden;margin-top:8px;box-shadow:inset 0 1px 3px #A4135C26}
.progress-track span{display:block;height:100%;background:linear-gradient(90deg,var(--batom),var(--magenta));border-radius:999px}
.exercise-card{scroll-margin-top:20px}
.exercise-heading>div{display:flex;align-items:center;gap:12px;min-width:0}
.exercise-heading h3{font-size:18px;line-height:1.3;margin:0}
.logged-set{padding:10px 13px;background:#EAF7EE;color:#1E6B45;border:1px solid #BFE6CC;border-radius:14px;margin:6px 0;font-size:13px;font-weight:700}
.quick-set{border-top:1.5px dashed #F6C9DD;padding-top:14px;margin-top:14px}
.quick-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:13px}
.quick-fields label:last-child{grid-column:1/-1}
.done-label{font-size:13.5px;color:#1E6B45;font-weight:800}
.complete-card{margin-bottom:28px}

/* Capa estática do exercício + temporizador */
.coach-illustration,.movement{background:linear-gradient(160deg,#FFEAF3,#EFE3FA);padding:12px;border:1.5px solid #FFC7DE;border-radius:22px;text-align:center;margin:13px 0}
.coach-illustration svg,.movement svg{display:block;width:100%;max-height:185px}
.coach-caption,.movement-caption{font-size:11.5px;color:var(--muted);margin-top:5px;font-weight:700}
.coach-instructions{background:#FFF4F9;padding:14px 16px;border:1.5px solid #FFC7DE;border-radius:20px;margin-bottom:14px;font-size:13.5px;line-height:1.55}
.coach-instructions summary{font-weight:800;cursor:pointer;padding:6px 0;color:var(--magenta);min-height:32px}
.coach-instructions ol{padding-left:20px;margin:8px 0}
.coach-warning{border-left:4px solid var(--batom);padding:8px 11px;background:#FFEAF3;border-radius:0 14px 14px 0}
.coach-timer{border:1.5px solid #E3A8CC;border-radius:22px;padding:16px;margin:14px 0;background:linear-gradient(160deg,#FFFDFE,#FFEAF3)}
.timer-title{font-size:12px;font-weight:800;color:var(--magenta);text-align:center;letter-spacing:.08em;text-transform:uppercase}
.timer-display{font-family:var(--serif);font-size:48px;line-height:1.2;letter-spacing:2px;font-variant-numeric:tabular-nums;text-align:center;margin:8px 0;color:var(--magenta);font-weight:800}
.coach-timer progress{width:100%;height:11px;accent-color:var(--batom)}
.timer-actions{display:flex;flex-wrap:wrap;justify-content:center;gap:7px;margin-top:10px}
.timer-actions .btn{font-size:12.5px}

/* Diário, agenda e cuidados */
.diary-checks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
.diary-check{display:flex;gap:10px;align-items:center;padding:13px 14px;background:#FFF4F9;border:1.5px solid #FFC7DE;border-radius:18px;font-size:13.5px;cursor:pointer;min-height:52px}
.diary-check input{width:21px;min-height:21px;flex:0 0 auto;accent-color:var(--magenta)}
.diary-check:has(input:checked){background:var(--renda);border-color:var(--batom);color:var(--magenta)}
.calendar-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
.calendar-head h3{margin:0;text-transform:capitalize}
.calendar-head a{display:grid;place-items:center;width:46px;height:46px;border-radius:50%;background:#FFE0EE;color:var(--magenta);font-size:26px;text-decoration:none;font-weight:800}
.calendar-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px}
.calendar-week{text-align:center;color:var(--magenta);font-size:12px;font-weight:800;padding:7px 0}
.calendar-day{min-height:56px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;text-decoration:none;color:var(--vinho);border-radius:16px;border:1.5px solid #F6C9DD;background:#FFFDFE}
.calendar-day strong{font-size:13.5px}
.calendar-day.today{background:linear-gradient(150deg,var(--batom),var(--magenta));color:#FFF;border-color:var(--magenta);box-shadow:0 7px 16px #FF4F9A55}
.cal-dots{display:flex;gap:3px;flex-wrap:wrap;justify-content:center;padding-top:3px;min-height:6px}
.cal-dot{display:inline-block;width:7px;height:7px;border-radius:50%}
.cal-training{background:#2E9E7B}.cal-feminine{background:var(--batom)}.cal-skin{background:#7B9FE0}.cal-hair{background:#9B7EDE}.cal-private{background:var(--dourado)}
.calendar-day.today .cal-dot{box-shadow:0 0 0 1.5px #FFF}
.cal-legend{display:flex;flex-wrap:wrap;gap:11px;font-size:11.5px;color:var(--muted);padding:15px 0 4px;font-weight:700}

@media(min-width:640px){
  .grid,.form{grid-template-columns:repeat(2,minmax(0,1fr))}
  .grid{gap:14px}.grid>.card{margin-bottom:0}
  .days{grid-template-columns:repeat(7,1fr)}
  .metric-grid{grid-template-columns:repeat(4,1fr)}
  .doors{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
  .cage-options{grid-template-columns:repeat(4,minmax(0,1fr))}
}
@media(min-width:760px){
  .shell{padding-bottom:36px}
  .shell>.nav{bottom:calc(16px + env(safe-area-inset-bottom))}
  .plan-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
  .quick-fields{grid-template-columns:repeat(3,minmax(0,1fr))}
  .quick-fields label:last-child{grid-column:auto}
}
@media(max-width:380px){
  .shell{width:calc(100% - 20px)}
  .card,.hero,.plan-card,.exercise-card{padding:17px;border-radius:24px}
  .hero h2{font-size:24px}.portal-hero h2{font-size:27px}
  .hero-mark,.hero-mark svg{width:62px;height:62px}
  .stats-strip strong{font-size:13.5px}
  .exercise-heading h3{font-size:16px}
  .shell>.nav a{font-size:10px}
  .diary-checks{grid-template-columns:1fr}
  .task{flex-direction:column;align-items:stretch}
  .task .btn{width:100%}
  .days{grid-template-columns:repeat(3,1fr)}
}
@media(prefers-reduced-motion:reduce){
  *,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}
}
"""

# Símbolo da identidade Princesa submissa: coroa dourada, laço rosa e coração.
BRAND_SVG = (
    '<svg viewBox="0 0 64 64" aria-hidden="true" focusable="false">'
    '<path d="M18 20 L24 9 L32 17 L40 9 L46 20 L44 26 L20 26 Z" fill="#C9A24B"/>'
    '<circle cx="24" cy="8" r="3" fill="#E3BC5E"/><circle cx="40" cy="8" r="3" fill="#E3BC5E"/>'
    '<circle cx="32" cy="15" r="3" fill="#FF4F9A"/>'
    '<path d="M32 34 C20 24 8 27 9 37 C10 46 24 44 32 38 C40 44 54 46 55 37 C56 27 44 24 32 34 Z" fill="#FF4F9A"/>'
    '<circle cx="32" cy="36" r="5" fill="#A4135C"/>'
    '<path d="M32 52 C26 45 20 47 21 52 C22 57 28 56 32 59 C36 56 42 57 43 52 C44 47 38 45 32 52 Z" fill="#A4135C"/>'
    '</svg>'
)
# Penteadeira delicada da princesinha (espelho, laço, frasquinhos).
VANITY_SVG = (
    '<svg viewBox="0 0 96 96" aria-hidden="true" focusable="false">'
    '<ellipse cx="48" cy="38" rx="24" ry="29" fill="#FFF9FC" stroke="#C9A24B" stroke-width="3.5"/>'
    '<ellipse cx="48" cy="38" rx="17" ry="22" fill="#FFE0EE"/>'
    '<path d="M40 26 C44 20 52 20 55 27" stroke="#FFF" stroke-width="4" fill="none" stroke-linecap="round"/>'
    '<path d="M48 12 C41 4 32 6 33 12 C34 18 43 17 48 14 C53 17 62 18 63 12 C64 6 55 4 48 12 Z" fill="#FF4F9A"/>'
    '<circle cx="48" cy="13" r="3.4" fill="#A4135C"/>'
    '<path d="M14 74 H82" stroke="#A4135C" stroke-width="4" stroke-linecap="round"/>'
    '<path d="M22 74 L19 90 M74 74 L77 90" stroke="#77204B" stroke-width="4" stroke-linecap="round"/>'
    '<rect x="24" y="60" width="8" height="14" rx="3" fill="#E9DEF7" stroke="#9B7EDE" stroke-width="1.6"/>'
    '<rect x="64" y="57" width="7" height="17" rx="3" fill="#FFD9E9" stroke="#FF4F9A" stroke-width="1.6"/>'
    '<path d="M48 62 C44 57 39 59 40 63 C41 67 45 66 48 69 C51 66 55 67 56 63 C57 59 52 57 48 62 Z" fill="#FF4F9A"/>'
    '</svg>'
)
NAV_ICONS = {
    "home": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20.5 C6 16 3.5 12.6 3.5 9.3 C3.5 6.4 5.7 4.5 8.2 4.5 C9.8 4.5 11.2 5.3 12 6.5 C12.8 5.3 14.2 4.5 15.8 4.5 C18.3 4.5 20.5 6.4 20.5 9.3 C20.5 12.6 18 16 12 20.5 Z"/></svg>',
    "workouts": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6.5 6.5v11M3.5 9v6M17.5 6.5v11M20.5 9v6M6.5 12h11"/></svg>',
    "calendar": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="15.5" rx="3.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>',
    "diary": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3.5h12.5v17H6z"/><path d="M6 3.5v17M10 8.5h5M10 12.5h5"/></svg>',
    "care": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3.5l1.8 5.2 5.2 1.8-5.2 1.8L12 17.5l-1.8-5.2L5 10.5l5.2-1.8z"/><path d="M18.5 16.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/></svg>',
}


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def fmt(value, unit=""):
    if value is None:
        return "—"
    return f"{value:g}{(' ' + unit) if unit else ''}"



def render_today(store, sessions, csrf_token):
    day, phase, series = program_phase(sessions)
    completed = sum(1 for s in sessions if guided_key(s) and s["status"] == "completed")
    planned = [s for s in sessions if guided_key(s) and s["status"] == "planned"]
    progress = f"Dia {min(day,90)} de 90" if day <= 90 else "Ciclo de 90 dias encerrado"
    cards = []
    for key, plan in CURVAS_PLANS.items():
        descriptions = " · ".join(esc(ex[0]) for ex in plan["exercises"][:2])
        cards.append(
            f'<article class="plan-card"><div class="plan-top"><span class="plan-letter">{key}</span>'
            f'<span class="pill">{esc(plan["focus"])}</span></div>'
            f'<h3>{esc(plan["title"])}</h3>'
            f'<p class="muted">{descriptions} e mais dois exercícios.</p>'
            f'<form method="post" action="?view=workouts&section=today&action=guided_start">'
            f'<input type="hidden" name="plan_key" value="{key}">'
            f'<button class="btn block" type="submit">Começar treino {key}</button></form></article>'
        )
    resumes = "".join(
        f'<a class="resume-link" href="?view=workouts&section=active&session_id={s["id"]}">'
        f'<strong>Continuar {esc(s["title"])}</strong><span>Retomar sessão ›</span></a>'
        for s in planned[:3]
    )
    resume_card = f'<section class="card compact"><h3>Em andamento</h3>{resumes}</section>' if resumes else ""
    return (
        '<section class="hero workout-hero"><div><p class="eyebrow">PROJETO CURVAS</p>'
        '<h2>Hora de cuidar das suas curvas.</h2>'
        '<p class="muted">Escolha um treino e registre as séries durante o exercício.</p>'
        f'</div><span class="hero-mark" aria-hidden="true">{VANITY_SVG}</span></section>'
        f'<div class="stats-strip"><div><strong>{progress}</strong><small>Etapa {phase}/3</small></div>'
        f'<div><strong>{completed}</strong><small>Treinos concluídos</small></div>'
        f'<div><strong>{series} séries</strong><small>Por exercício</small></div></div>'
        f'{resume_card}'
        '<section class="section-heading"><div><p class="eyebrow">3 DIAS POR SEMANA</p><h2>Escolha seu treino</h2></div></section>'
        '<div class="plan-grid">' + "".join(cards) + '</div>'
        '<div class="card compact"><h3>Antes de começar</h3>'
        '<p class="muted">Modelos iniciais, não personalizados. Comece sem carga ou com resistência leve. '
        'Não treine com dor. Se houver lesão, limitação ou dúvida sobre a execução, adapte com orientação profissional. '
        'Reserve cerca de 5 minutos para aquecer e faça pausas conforme sua necessidade. '
        'Descanse aproximadamente 48 horas entre sessões intensas do mesmo grupo muscular.</p></div>'
        '<div class="extra-link"><a href="?view=workouts&section=history">Histórico de treinos</a>'
        '<a href="?view=workouts&section=routine">Minha rotina</a>'
        '<a href="?view=workouts&section=plan">Planejamento manual</a></div>'
    )


def render_active(store, sessions, session_id, csrf_token):
    session = next((s for s in sessions if s["id"] == session_id), None)
    if not session or not guided_key(session):
        return ('<section class="card"><h2>Treino não encontrado</h2>'
                '<p class="muted">Abra a lista de treinos para escolher uma sessão.</p>'
                '<a class="btn" href="?view=workouts&section=today">Ver treinos</a></section>')
    key = guided_key(session)
    plan = CURVAS_PLANS[key]
    _, _, target = program_phase(sessions)
    sets = store.sets(session["id"])
    completed = sum(min(target, sum(s["exercise_name"] == ex[0] for s in sets)) for ex in plan["exercises"])
    total = len(plan["exercises"]) * target
    pct = int(100 * completed / total)
    cards = []
    for idx, (exercise, reps, tip) in enumerate(plan["exercises"]):
        previous = [s for s in sets if s["exercise_name"] == exercise]
        count = len(previous)
        history = "".join(
            f'<div class="logged-set">✓ Série {s["set_number"]} · {s["reps"]} rep.'
            f'{" · " + fmt(s["resistance"], s["resistance_unit"]) if s["resistance"] is not None else ""}</div>'
            for s in previous
        )
        if session["status"] != "planned":
            form = '<p class="help">Sessão encerrada.</p>'
        elif count >= target:
            form = '<p class="done-label">✓ Exercício concluído nesta etapa</p>'
        else:
            form = (
                f'<form class="quick-set" method="post" action="?view=workouts&section=active&action=guided_set">'
                f'<input type="hidden" name="session_id" value="{session["id"]}">'
                f'<input type="hidden" name="exercise_index" value="{idx}">'
                f'<div class="quick-fields"><label>Repetições<input name="reps" type="number" inputmode="numeric" min="1" max="100" value="{reps.split("–")[0]}" required></label>'
                f'<label>Resistência (opcional)<input name="resistance" type="number" inputmode="decimal" min="0" max="1000" step="0.1" placeholder="Sem carga"></label>'
                f'<label>Tipo<select name="resistance_unit"><option value="kg">kg</option>'
                f'<option value="elástico">Elástico</option><option value="peso corporal">Peso corporal</option></select></label></div>'
                f'<button class="btn block" type="submit">Registrar série {count + 1}</button></form>'
            )
        cards.append(
            f'<article class="exercise-card" id="ex{idx}">'
            f'<div class="exercise-heading"><div><span class="exercise-counter">{idx+1:02d}</span>'
            f'<h3>{esc(exercise)}</h3></div><span class="pill">{count}/{target} séries</span></div>'
            f'{coach.exercise_guide(exercise)}'
            f'<p class="muted"><strong>{reps} repetições sugeridas.</strong> {esc(tip)}</p>'
            f'{history}{form}</article>'
        )
    end_form = ""
    if session["status"] == "planned":
        end_form = (
            '<form method="post" action="?view=workouts&section=active&action=guided_complete">'
            f'<input type="hidden" name="session_id" value="{session["id"]}">'
            '<button class="btn block" type="submit">Concluir treino</button></form>'
        )
    status_note = "<p class='done-label'>Treino concluído. Você pode ver o histórico.</p>" if session["status"] == "completed" else ""
    return (
        '<div class="active-header"><a class="back-link" href="?view=workouts&section=today">‹ Todos os treinos</a>'
        f'<p class="eyebrow">TREINO {key} · {esc(session["scheduled_for"])}</p>'
        f'<h2>{esc(plan["title"])}</h2><p class="muted">Registre cada série à medida que terminar. '
        'Faça pausas e pare caso sinta dor.</p>'
        f'<div class="progress-meta"><strong>{completed} de {total} séries</strong><span>{pct}% registrado</span></div>'
        f'<div class="progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="{total}" aria-valuenow="{completed}">'
        f'<span style="width:{pct}%"></span></div></div>'
        + "".join(cards) + status_note
        + '<section class="card complete-card"><h3>Terminou por hoje?</h3>'
        '<p class="muted">Só conclua quando encerrar sua sessão. Se ainda não terminou, ela ficará disponível para continuar.</p>'
        + end_form + '</section>'
    )


def render_page(store, view="home", notice="", section="", form_data=None, csrf_token="", session_id=None):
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
            icon = NAV_ICONS.get(key, "") if not local else ""
            links.append(f'<a class="{cls}" href="{href}"{current}>{icon}<span>{caption}</span></a>')
        return f'<nav class="nav {"subnav" if local else ""}" aria-label="{label}">{"".join(links)}</nav>'

    nav = nav_links([("home", "Hoje", "?view=home"), ("workouts", "Treinar", "?view=workouts&section=today"), ("calendar", "Agenda", "?view=calendar"), ("diary", "Diário", "?view=diary"), ("care", "Cuidados", "?view=care")], view, "Navegação principal")
    parts = []
    if notice:
        notice_class = "notice error" if notice.startswith("Erro:") else "notice"
        parts.append(f'<div class="{notice_class}" role="status">{esc(notice)}</div>')

    if view == "diary":
        chosen = form_data.get("day") or date.today().isoformat()
        try:
            chosen = personal._day(chosen)
        except ValueError:
            chosen = date.today().isoformat()
        parts.append(personal.render_diary(store, chosen))
    elif view == "care":
        parts.append(personal.render_care(store))
    elif view == "calendar":
        raw_month = section if re.fullmatch(r"\d{4}-\d{2}", section or "") else date.today().strftime("%Y-%m")
        year, month = (int(p) for p in raw_month.split("-"))
        if not 2020 <= year <= 2100 or not 1 <= month <= 12:
            year, month = date.today().year, date.today().month
        parts.append(personal.render_calendar(store, year, month, form_data.get("private") == "1"))
    elif view == "home":
        next_html = f'<p class="record-title">{esc(next_session["title"])}</p><p class="record-meta">{esc(next_session["scheduled_for"])}</p>' if next_session else '<p class="empty">Nenhuma sessão programada ainda.</p>'
        latest_html = '<p class="empty">Registre sua primeira avaliação para iniciar o histórico.</p>'
        if latest:
            latest_html = '<div class="metric-grid">' + "".join(f'<div class="metric"><small>{label}</small><strong>{fmt(latest.get(key),unit)}</strong></div>' for key,label,unit in [("weight_kg","Peso","kg"),("waist_cm","Cintura","cm"),("hips_cm","Quadril","cm"),("waist_hip_ratio","RCQ","")]) + '</div>'
        parts.append(portal.render_hoje(store))
        parts.append(f'<div class="grid"><article class="card"><p class="eyebrow">MEU CORPO</p><p class="muted">Medidas, histórico e evolução.</p><a class="btn secondary" href="?view=body&section=history">Abrir Meu Corpo</a></article><article class="card"><p class="eyebrow">NUTRIÇÃO</p><p class="muted">Cardápiozinho planejado, sem prescrição.</p><a class="btn secondary" href="?view=nutrition">Ver nutrição</a></article></div>')
        parts.append(f'<section class="hero"><div><p class="eyebrow">UM PASSO DE CADA VEZ</p><h2>Sua evolução, no seu ritmo.</h2><p class="muted">Um espaço privado para acompanhar treinos, medidas e conquistas reais.</p></div><span class="hero-mark" aria-hidden="true">{VANITY_SVG}</span></section><div class="grid"><article class="card"><p class="eyebrow">PRÓXIMO TREINO</p>{next_html}<a class="btn secondary" href="?view=workouts&section=today">Começar treino</a></article><article class="card"><p class="eyebrow">ÚLTIMA AVALIAÇÃO</p>{latest_html}<a class="btn secondary" href="?view=body&section=history">Ver medidas</a></article></div><article class="card"><h3>Perfil básico</h3><form class="form" method="post" action="?view=home&action=profile"><label>Nome ou apelido<input name="display_name" maxlength="80" value="{esc(form_data.get("display_name", profile["display_name"]))}"></label><label>Idade (anos)<input name="age" type="number" min="13" max="120" value="{esc(form_data.get("age", profile["age"]))}"></label><label>Altura (cm)<input name="height_cm" type="number" min="80" max="250" step="0.1" value="{esc(form_data.get("height_cm", profile["height_cm"]))}"></label><div><button class="btn">Salvar perfil</button></div></form></article>')

    elif view == "nutrition":
        info = portal.level_info(store)
        unlocked = info["level"] >= 3
        parts.append(f'<section class="hero"><div><p class="eyebrow">NUTRIÇÃO · PLANEJADO</p><h2>Cardápiozinho da princesinha</h2><p class="muted">Módulo em breve, compartilhando perfil e medidas já existentes, sem cadastro duplicado e sem prescrição médica.</p></div><span class="hero-mark" aria-hidden="true">{VANITY_SVG}</span></section><article class="card"><h3>'+("Desbloqueado no nível 3" if unlocked else "Desbloqueia no nível 3 · Princesa em treino")+'</h3><p class="muted">Quando entrar, o cardápio da semana aparece aqui e no roteirinho de Hoje. Por enquanto é somente o espaço reservado e planejado.</p><a class="btn secondary" href="?view=home">Voltar para Hoje</a></article>')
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

    elif view == "workouts" and section in ("", "today", "active"):
        if section == "active":
            parts.append(render_active(store, sessions, session_id, csrf_token))
        else:
            parts.append(render_today(store, sessions, csrf_token))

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
<title>Sissy Me</title>
<style>{CSS}</style>
</head>
<body><div class="shell">
<header class="app-header"><span class="brand-mark" role="img" aria-label="Laço, coração e coroa da princesinha">{BRAND_SVG}</span><div><p class="eyebrow">Princesa submissa · seu espaço</p><h1>Sissy Me</h1></div></header>
<main>{"".join(parts)}</main>
{nav}
<footer class="footer">Dados armazenados no seu Home Assistant · {VERSION}</footer>
</div><script defer src="./assets/coach.js"></script></body></html>"""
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

    def send_js(self, script):
        body = script.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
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
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; script-src 'self'; form-action 'self'; base-uri 'self'; frame-ancestors 'self'")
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

    def body_multipart(self):
        """Lê formulário com fotinho. Limite próprio; conteúdo nunca vai para log."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(400, "invalid_body", "Content-Length inválido.")
        if length <= 0 or length > MAX_PHOTO_BODY:
            raise ApiError(413, "invalid_body", "Fotinho acima do limite de 4 MiB.")
        ctype = self.headers.get("Content-Type", "")
        match = re.search(r"boundary=([^;]+)", ctype)
        if "multipart/form-data" not in ctype or not match:
            raise ApiError(400, "invalid_body", "Envie a fotinho pelo formulário do álbum.")
        boundary = match.group(1).strip().strip('"').encode()
        raw = self.rfile.read(length)
        data = {}
        for part in raw.split(b"--" + boundary):
            if b"\r\n\r\n" not in part:
                continue
            head, payload = part.split(b"\r\n\r\n", 1)
            payload = payload.rstrip(b"\r\n")
            name_match = re.search(rb'name="([^"]+)"', head)
            if not name_match:
                continue
            name = name_match.group(1).decode("utf-8", "ignore")
            if b"filename=" in head:
                data[name] = payload
            else:
                data[name] = payload.decode("utf-8", "ignore")
        return data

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

    def send_photo(self, photo_id):
        found = portal.photo_path(self.store, photo_id)
        if not found:
            return self.send_json(404, {"error":{"code":"not_found","message":"Fotinho não encontrada."}})
        file_path, mime = found
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.route_path()
        if path is None:
            return self.send_json(403, {"error":{"code":"forbidden","message":"Acesso permitido somente pelo Ingress válido."}})
        if path == "/assets/coach.js":
            return self.send_js(coach_script())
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
        if query.get("view", [""])[0] == "album_photo":
            raw_id = query.get("id", [""])[0]
            return self.send_photo(int(raw_id) if raw_id.isdecimal() and len(raw_id) < 12 else -1)
        view = query.get("view", ["home"])[0]
        if view not in ("home", "body", "workouts", "calendar", "diary", "care", "nutrition"): view = "home"
        notice = query.get("saved", [""])[0]
        section = query.get("month", [""])[0] if view == "calendar" else query.get("section", [""])[0]
        sid = query.get("session_id", [""])[0]
        session_id = int(sid) if sid.isdecimal() and len(sid) < 12 else None
        return self.send_html(render_page(self.store, view, notice, section, form_data={"day":query.get("day", [date.today().isoformat()])[0], "private":query.get("private", ["0"])[0]}, csrf_token=self.csrf_token, session_id=session_id))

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
            data = self.body_multipart() if action == "cage_photo" else self.body()
            submitted = data.pop("_csrf", "")
            if not isinstance(submitted, str) or len(submitted) > 256 or not hmac.compare_digest(submitted, self.csrf_token):
                return self.send_json(403, {"error":{"code":"forbidden","message":"Sessão do formulário inválida. Reabra a página e tente novamente."}})
            if action == "task_toggle":
                portal.toggle_task(self.store, data.get("day") or date.today().isoformat(), data.get("task_key", ""))
            elif action == "cage_set":
                portal.set_cage(self.store, data.get("day") or date.today().isoformat(), data.get("mode", "none"))
                # Diário e gaiolinha contam a mesma história, sem duplicar a marcação.
                day = data.get("day") or date.today().isoformat()
                row = personal.day_record(self.store, day)
                row["chastity"] = 1 if data.get("mode", "none") != "none" else 0
                personal.save_day(self.store, {"day": day, **row})
            elif action == "cage_photo":
                portal.save_photo(self.store, data.get("day") or date.today().isoformat(), data.get("photo", b""))
            elif action == "photo_delete":
                portal.delete_photo(self.store, integer(data.get("photo_id"), "photo_id", 1, 2147483647))
            elif action == "diary_save":
                personal.save_day(self.store, data)
            elif action == "hair_save":
                personal.save_hair(self.store, data)
            elif action == "profile": self.store.save_profile(data)
            elif action == "measurement": self.store.add_measurement(data)
            elif action == "schedule":
                try:
                    data["days"] = [int(day) for day in data.get("days", [])]
                except (ValueError, TypeError):
                    raise ApiError(400, "invalid_field", "Dias da semana inválidos.")
                self.store.save_preferences(data)
            elif action == "session": self.store.add_session(data)
            elif action == "guided_start":
                created = self.store.start_guided_session(data.get("plan_key"))
            elif action == "guided_set":
                sid = integer(data.get("session_id"), "session_id", 1, 2147483647)
                idx = integer(data.get("exercise_index"), "exercise_index", 0, 10)
                if sid is None or idx is None:
                    raise ApiError(400, "invalid_field", "Sessão ou exercício inválido.")
                self.store.add_guided_set(sid, idx, data)
            elif action == "guided_complete":
                sid = integer(data.get("session_id"), "session_id", 1, 2147483647)
                if sid is None or not any(s["id"] == sid and guided_key(s) for s in self.store.sessions()):
                    raise ApiError(400, "invalid_session", "Sessão inválida.")
                self.store.update_session(sid, {"status": "completed"})
            elif action == "status": self.store.update_session(integer(data.get("session_id"), "session_id", 1, 2147483647), data)
            elif action == "set": self.store.add_set(integer(data.get("session_id"), "session_id", 1, 2147483647), data)
            else: raise ApiError(404, "not_found", "Ação não encontrada.")
            section = {"measurement": "register", "schedule": "routine", "session": "plan", "status": "history", "set": "history", "guided_start":"active", "guided_set":"active", "guided_complete":"today"}.get(action)
            target = {"view": view, "saved": "Registro salvo."}
            if section:
                target["section"] = section
            if action == "diary_save":
                target["day"] = data["day"]
            if action == "guided_start":
                target["session_id"] = created["id"]
            elif action == "guided_set":
                target["session_id"] = sid
            location = (base or "") + "/?" + urlencode(target)
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except ApiError as exc:
            section = query.get("section", [""])[0]
            return self.send_html(render_page(self.store, view, f"Erro: {exc.message}", section, data, csrf_token=self.csrf_token, session_id=int(data["session_id"]) if str(data.get("session_id", "")).isdecimal() else None))
        except (ValueError, TypeError):
            section = query.get("section", [""])[0]
            return self.send_html(render_page(self.store, view, "Erro: valor de formulário inválido.", section, data, csrf_token=self.csrf_token, session_id=int(data["session_id"]) if str(data.get("session_id", "")).isdecimal() else None))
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



def coach_script():
    from pathlib import Path
    return (Path(__file__).resolve().parent / "coach.js").read_text(encoding="utf-8")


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
