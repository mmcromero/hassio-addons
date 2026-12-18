"""Sissy Me: diário pessoal, calendário e planejamento de autocuidado.

Sem dependências externas; somente o banco SQLite privado do add-on.
Não escrever conteúdos íntimos em logs ou no repositório.
"""
from calendar import monthrange
from datetime import date, timedelta
import html
import re

FIELDS = ("feminine", "chastity", "orgasm", "skin_am", "skin_pm")
REGIONS = ("Pernas", "Axilas", "Braços", "Virilha externa", "Rosto", "Outras")
METHODS = ("Cera", "Lâmina", "Aparador", "Depilador elétrico", "Outro")
WEEKDAYS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")


def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _day(value):
    if not isinstance(value, str):
        raise ValueError("Data inválida.")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Data inválida.")


def initialize(store):
    with store.db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS personal_diary(
            day TEXT PRIMARY KEY,
            feminine INTEGER NOT NULL DEFAULT 0 CHECK(feminine IN (0,1)),
            chastity INTEGER NOT NULL DEFAULT 0 CHECK(chastity IN (0,1)),
            orgasm INTEGER NOT NULL DEFAULT 0 CHECK(orgasm IN (0,1)),
            skin_am INTEGER NOT NULL DEFAULT 0 CHECK(skin_am IN (0,1)),
            skin_pm INTEGER NOT NULL DEFAULT 0 CHECK(skin_pm IN (0,1)),
            note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS hair_care(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT NOT NULL,
            region TEXT NOT NULL,
            method TEXT NOT NULL,
            repeat_days INTEGER NOT NULL CHECK(repeat_days BETWEEN 1 AND 90),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS hair_care_day ON hair_care(day DESC);
        """)


def save_day(store, data):
    day = _day(data.get("day", ""))
    note = data.get("note", "")
    if not isinstance(note, str) or len(note) > 500:
        raise ValueError("A nota pode ter no máximo 500 caracteres.")
    flags = {key: 1 if data.get(key) in ("on", "1", 1, True) else 0 for key in FIELDS}
    with store.db() as con:
        con.execute("""INSERT INTO personal_diary(day,feminine,chastity,orgasm,skin_am,skin_pm,note)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(day) DO UPDATE SET
            feminine=excluded.feminine,chastity=excluded.chastity,orgasm=excluded.orgasm,
            skin_am=excluded.skin_am,skin_pm=excluded.skin_pm,note=excluded.note,
            updated_at=CURRENT_TIMESTAMP""",
            (day, *[flags[k] for k in FIELDS], note.strip()))
    return day


def day_record(store, day):
    day = _day(day)
    with store.db() as con:
        row = con.execute("SELECT * FROM personal_diary WHERE day=?", (day,)).fetchone()
    return dict(row) if row else {"day": day, **{field: 0 for field in FIELDS}, "note": ""}


def save_hair(store, data):
    day = _day(data.get("day", ""))
    region, method = data.get("region"), data.get("method")
    if region not in REGIONS or method not in METHODS:
        raise ValueError("Selecione a região e o método.")
    try:
        repeat = int(data.get("repeat_days", ""))
    except (TypeError, ValueError):
        raise ValueError("Intervalo inválido.")
    if not 1 <= repeat <= 90:
        raise ValueError("O intervalo deve estar entre 1 e 90 dias.")
    note = data.get("note", "")
    if not isinstance(note, str) or len(note) > 300:
        raise ValueError("Observação muito longa.")
    with store.db() as con:
        con.execute("INSERT INTO hair_care(day,region,method,repeat_days,note) VALUES(?,?,?,?,?)",
                    (day, region, method, repeat, note.strip()))
    return day


def hair_history(store, limit=24):
    with store.db() as con:
        rows = con.execute("SELECT id,day,region,method,repeat_days,note FROM hair_care ORDER BY day DESC,id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def month_records(store, year, month):
    if not (2020 <= year <= 2100 and 1 <= month <= 12):
        raise ValueError("Mês fora do intervalo.")
    beginning = date(year, month, 1).isoformat()
    ending = date(year, month, monthrange(year, month)[1]).isoformat()
    with store.db() as con:
        diary = [dict(row) for row in con.execute(
            "SELECT * FROM personal_diary WHERE day BETWEEN ? AND ?", (beginning, ending))]
        hair = [dict(row) for row in con.execute(
            "SELECT id,day,region,method,repeat_days FROM hair_care WHERE day BETWEEN ? AND ?", (beginning, ending))]
        workouts = [dict(row) for row in con.execute(
            "SELECT id,scheduled_for,title,status FROM workout_sessions WHERE scheduled_for BETWEEN ? AND ? AND status='completed'",
            (beginning, ending))]
        cage = []
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cage_days'").fetchone():
            cage = [dict(row) for row in con.execute(
                "SELECT day,mode FROM cage_days WHERE day BETWEEN ? AND ? AND mode<>'none'",
                (beginning, ending))]
    return {"diary": diary, "hair": hair, "workouts": workouts, "cage": cage}


def _chips(row):
    labels = [("feminine", "Expressão feminina"), ("chastity", "Castidade"), ("orgasm", "Orgasmo"),
              ("skin_am", "Pele de manhã"), ("skin_pm", "Pele à noite")]
    return "".join(f'<span class="pill">{label}</span> ' for key, label in labels if row.get(key))


def render_diary(store, chosen):
    row = day_record(store, chosen)
    groups = [
        ("feminine", "Me expressei no feminino"),
        ("chastity", "Dia em castidade"),
        ("orgasm", "Orgasmo"),
        ("skin_am", "Cuidados da manhã"),
        ("skin_pm", "Cuidados da noite"),
    ]
    checks = "".join(
        f'<label class="diary-check"><input type="checkbox" name="{key}" {"checked" if row[key] else ""}>'
        f'<span>{label}</span></label>' for key,label in groups
    )
    return (
        '<section class="hero"><div><p class="eyebrow">SISSY ME · MEU ESPAÇO</p>'
        '<h2>Meu diário</h2><p class="muted">Registre o que quiser. Nenhum item é obrigatório.</p></div></section>'
        '<article class="card"><h3>Registrar meu dia</h3>'
        '<form method="post" class="form" action="?view=diary&action=diary_save">'
        f'<label>Data<input type="date" name="day" value="{_esc(chosen)}" required></label>'
        f'<div class="diary-checks full">{checks}</div>'
        f'<label class="full">Como me senti? (opcional)<textarea maxlength="500" name="note">{_esc(row["note"])}</textarea></label>'
        '<div><button class="btn" type="submit">Salvar meu dia</button></div></form></article>'
        '<div class="card"><h3>Rotina da pele</h3>'
        '<p class="muted"><strong>Manhã:</strong> limpeza suave, hidratante e protetor solar apropriado.</p>'
        '<p class="muted"><strong>Noite:</strong> limpeza suave e hidratante. Ajuste à sensibilidade da pele.</p>'
        '<p class="muted"><strong>Semanal (opcional):</strong> revisar a necessidade de esfoliação. '
        'Evite esfoliar pele irritada ou recém-depilada.</p>'
        '<a class="btn secondary" href="?view=care">Ver meus cuidados</a></div>'
        '<div class="card"><h3>Privacidade</h3><p class="muted">Registros íntimos ficam no banco local do '
        'Home Assistant. Pessoas com acesso administrativo ao host ou aos backups podem acessá-los. '
        'Sem notificações íntimas automáticas.</p></div>'
    )


def render_care(store):
    today = date.today().isoformat()
    history = hair_history(store)
    schedule = {}
    for entry in history:
        if entry["region"] not in schedule:
            schedule[entry["region"]] = entry
    due = "".join(
        f'<div class="record"><p class="record-title">{_esc(x["region"])} · {_esc(x["method"])}</p>'
        f'<p class="record-meta">Última: {_esc(x["day"])} · Próxima data sugerida: '
        f'{_esc((date.fromisoformat(x["day"])+timedelta(days=x["repeat_days"])).isoformat())}'
        f' · a cada {x["repeat_days"]} dias</p></div>'
        for x in schedule.values()
    ) or '<p class="empty">Nenhum ciclo cadastrado ainda.</p>'
    region_options = "".join(f'<option value="{_esc(x)}">{_esc(x)}</option>' for x in REGIONS)
    method_options = "".join(f'<option value="{_esc(x)}">{_esc(x)}</option>' for x in METHODS)
    return (
        '<section class="hero"><div><p class="eyebrow">CUIDADOS PESSOAIS</p><h2>Pele e depilação</h2>'
        '<p class="muted">Uma rotina adaptável à sua pele e ao seu ritmo.</p></div></section>'
        '<article class="card"><h3>Minha rotina sugerida</h3>'
        '<div class="record"><strong>Todos os dias · manhã</strong>'
        '<p class="muted">Limpeza suave, hidratante e proteção solar.</p></div>'
        '<div class="record"><strong>Todos os dias · noite</strong>'
        '<p class="muted">Limpeza suave e hidratação.</p></div>'
        '<div class="record"><strong>Uma vez por semana · opcional</strong>'
        '<p class="muted">Avaliar esfoliação suave apenas se a pele tolerar. Não usar sobre irritação.</p></div>'
        '<a class="btn secondary" href="?view=diary">Marcar cuidados do dia</a></article>'
        '<article class="card"><h3>Registrar depilação</h3>'
        '<form class="form" method="post" action="?view=care&action=hair_save">'
        f'<label>Data<input type="date" name="day" value="{today}" required></label>'
        f'<label>Região<select name="region">{region_options}</select></label>'
        f'<label>Método<select name="method">{method_options}</select></label>'
        '<label>Repetir após quantos dias?<input type="number" name="repeat_days" min="1" max="90" value="28" required></label>'
        '<label class="full">Observações (opcional)<textarea name="note" maxlength="300"></textarea></label>'
        '<button class="btn" type="submit">Salvar depilação</button></form>'
        '<p class="help">28 dias é apenas um valor inicial editável, não um intervalo obrigatório. '
        'Ajuste conforme método, crescimento dos pelos e recuperação da pele. Não depile pele lesionada ou irritada.</p>'
        '</article>'
        f'<article class="card"><h3>Próximos ciclos</h3>{due}</article>'
    )


def render_calendar(store, year, month, private=False):
    data = month_records(store, year, month)
    diary = {r["day"]:r for r in data["diary"]}
    hair = {r["day"] for r in data["hair"]}
    workout = {r["scheduled_for"] for r in data["workouts"]}
    cage = {r["day"] for r in data.get("cage", [])}
    first = date(year,month,1)
    count = monthrange(year,month)[1]
    left = first-timedelta(days=1)
    right = first+timedelta(days=count)
    cells = ['<div class="calendar-week">S</div>','<div class="calendar-week">T</div>',
             '<div class="calendar-week">Q</div>','<div class="calendar-week">Q</div>',
             '<div class="calendar-week">S</div>','<div class="calendar-week">S</div>',
             '<div class="calendar-week">D</div>']
    cells.extend('<div aria-hidden="true"></div>' for _ in range(first.weekday()))
    for n in range(1,count+1):
        day = date(year,month,n).isoformat()
        row = diary.get(day,{})
        dots=[]
        if day in workout: dots.append('<span class="cal-dot cal-training" title="Treino concluído"></span>')
        if row.get("feminine"): dots.append('<span class="cal-dot cal-feminine" title="Expressão feminina"></span>')
        if row.get("skin_am") or row.get("skin_pm"): dots.append('<span class="cal-dot cal-skin" title="Cuidados com a pele"></span>')
        if day in hair: dots.append('<span class="cal-dot cal-hair" title="Depilação"></span>')
        if private and (row.get("chastity") or row.get("orgasm") or day in cage):
            dots.append('<span class="cal-dot cal-private" title="Registro íntimo"></span>')
        label = ", ".join(["treino" if day in workout else "", "expressão feminina" if row.get("feminine") else "",
                           "cuidados" if row.get("skin_am") or row.get("skin_pm") else "", "depilação" if day in hair else ""]).strip(", ")
        today_cls = " today" if day == date.today().isoformat() else ""
        cells.append(f'<a class="calendar-day{today_cls}" href="?view=diary&day={day}" aria-label="{day} {_esc(label)}">'
                     f'<strong>{n}</strong><span class="cal-dots">{"".join(dots)}</span></a>')
    toggle = f'?view=calendar&month={year:04d}-{month:02d}&private={0 if private else 1}'
    totals = {"treino":len(workout),"feminino":sum(bool(r["feminine"]) for r in data["diary"]),
              "pele":sum(bool(r["skin_am"] or r["skin_pm"]) for r in data["diary"]), "depilação":len(hair)}
    stats = " · ".join(f'{v} {k}' for k,v in totals.items())
    return (
        '<section class="hero"><div><p class="eyebrow">SISSY ME · ACOMPANHAMENTO</p>'
        '<h2>Meu calendário</h2><p class="muted">Treinos, expressão feminina e autocuidado no mesmo lugar.</p></div></section>'
        '<article class="card"><div class="calendar-head">'
        f'<a href="?view=calendar&month={left.year:04d}-{left.month:02d}" aria-label="Mês anterior">‹</a>'
        f'<h3>{month:02d}/{year}</h3>'
        f'<a href="?view=calendar&month={right.year:04d}-{right.month:02d}" aria-label="Próximo mês">›</a></div>'
        f'<div class="calendar-grid">{"".join(cells)}</div>'
        '<div class="cal-legend"><span>● Treino</span><span>● Expressão</span>'
        '<span>● Pele</span><span>● Depilação</span></div>'
        f'<p class="muted">{_esc(stats)} neste mês.</p>'
        f'<a class="btn secondary" href="{toggle}">'
        f'{"Ocultar" if private else "Mostrar"} registros íntimos no calendário</a>'
        '<p class="help">O calendário oculta indicadores íntimos por padrão. Toque num dia para abrir o registro.</p>'
        '</article>'
    )


def movement_visual(name):
    """Imagem de capa SVG estática; vídeos e GIFs estão estacionados."""
    name = name.lower()
    if "pélvica" in name or "ponte" in name:
        kind, title = "bridge", "Elevação de quadril"
    elif "agachamento" in name or "sentar e levantar" in name:
        kind, title = "squat", "Flexão e extensão de pernas"
    elif "abdução" in name or "laterais" in name:
        kind, title = "side", "Movimento lateral controlado"
    else:
        kind, title = "leg", "Movimento de perna controlado"
    return (
        f'<div class="movement movement-{kind}" role="img" aria-label="Imagem de capa estática: {_esc(title)}">'
        '<svg viewBox="0 0 240 130" aria-hidden="true" focusable="false">'
        '<path d="M20 115 H220" stroke="#E3A8CC" stroke-width="3"/>'
        '<g class="movement-body" stroke="#A4135C" stroke-width="8" stroke-linecap="round" fill="none">'
        '<circle cx="120" cy="34" r="12" fill="#FFD9E9" stroke-width="4"/>'
        '<path d="M120 22 C114 15 106 17 107 22 C108 27 115 26 120 24 C125 26 132 27 133 22 C134 17 126 15 120 22 Z" fill="#FF4F9A" stroke="none"/>'
        '<path d="M120 46 L120 78 M120 57 L94 78 M120 57 L146 78 M120 78 L98 106 M120 78 L143 106"/>'
        '</g></svg><span class="movement-caption">Imagem de capa · repita com controle</span></div>'
    )
