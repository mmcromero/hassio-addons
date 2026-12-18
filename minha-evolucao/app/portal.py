"""Sissy Me: portal da princesinha — roteirinho, gaiolinha, pontos e níveis.

Sem dependências externas; somente o banco SQLite privado do add-on e a
pasta ``album`` ao lado dele. Tabelas aditivas: nada do que já existe é
alterado. Não escrever conteúdos íntimos em logs ou no repositório.
"""
from datetime import date, datetime, timedelta
import html
import os
from pathlib import Path
import re
import uuid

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

# chave -> (período, rótulo, pontos)
TASKS = {
    "pele_manha": ("manhã", "Cuidados com a pele da manhã", 10),
    "maquiagem": ("manhã", "Maquiagem", 10),
    "roupa_acessorio": ("manhã", "Roupa e acessório do dia", 15),
    "treino": ("tarde", "Treino", 40),
    "hidratacao": ("tarde", "Hidratação", 10),
    "postura_passinhos": ("tarde", "Postura e passinhos", 15),
    "pele_noite": ("noite", "Cuidados com a pele da noite", 10),
    "diario_humor": ("noite", "Diário e humor", 15),
    "preparar_roupa": ("noite", "Preparar a roupa de amanhã", 10),
    "desafio": ("desafio", "Desafio do dia", 25),
}

CHALLENGES = [
    "Escolha um acessório que faça você se sentir bonita e use por um tempinho.",
    "Passe um batom ou gloss e sorria para o espelho.",
    "Faça dez passinhos lentos e caprichados pelo quarto.",
    "Arrume a gaveta das suas coisinhas fofas.",
    "Tire uma fotinho do look de hoje, só para você.",
    "Escreva três coisinhas boas do dia no diário.",
    "Prepare um chazinho e relaxe sem pressa.",
    "Escolha a roupa de amanhã com carinho.",
    "Passe creme nas mãos e nas pernas, com calma.",
    "Dance uma música que você ama.",
]

CAGE_POINTS = {"none": 0, "night": 10, "day": 15, "full": 30}
CAGE_LABELS = {
    "none": "Hoje não",
    "night": "Só à noite",
    "day": "Só durante o dia",
    "full": "Dia inteiro",
}

# dias seguidos de ofensiva -> bônus de pontos (uma vez por sequência)
MILESTONES = {3: 15, 7: 40, 14: 90, 30: 200}

PHOTO_POINTS = 10
MAX_PHOTO_BYTES = 3 * 1024 * 1024

# (número, nome, limiar de pontos, conteúdo desbloqueado, recompensa)
LEVELS = [
    (1, "Bonequinha", 0, "Roteirinho básico", "Selinho de boas-vindas"),
    (2, "Princesinha", 500, "Passinhos de salto e desafio do dia",
     "Selinho de laço"),
    (3, "Princesa em treino", 1200,
     "Maquiagem completa e cardápio da semana (planejado)",
     "Título e tema lilás"),
    (4, "Princesa obediente", 2200, "Desafios mais ousados e ritual completo",
     "Dia de folga da ofensiva"),
    (5, "Princesa da casa", 3500, "Treino especial e desafios semanais",
     "Coroa dourada e tema boudoir"),
]

_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _parse_day(value):
    """Aceita date ou texto ISO (AAAA-MM-DD); devolve um date."""
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not _DAY_RE.match(value.strip()):
        raise ValueError("Data inválida. Use o formato AAAA-MM-DD.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError("Data inválida. Use o formato AAAA-MM-DD.")


def _day(value):
    return _parse_day(value).isoformat()


def greeting(hour=None):
    """Saudação da princesinha conforme o horário local."""
    if hour is None:
        hour = datetime.now().hour
    if 5 <= hour < 12:
        return "Bom dia, princesinha"
    if 12 <= hour < 18:
        return "Boa tarde, princesinha"
    return "Boa noite, princesinha"


def challenge_for(day):
    """Desafio gentil do dia, rotativo pela data."""
    return CHALLENGES[_parse_day(day).toordinal() % len(CHALLENGES)]


def initialize(store):
    """Cria as tabelas do portal se ainda não existirem (aditivo)."""
    with store.db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS portal_tasks(
            day TEXT NOT NULL,
            task_key TEXT NOT NULL,
            points INTEGER NOT NULL CHECK(points >= 0),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(day, task_key)
        );
        CREATE INDEX IF NOT EXISTS portal_tasks_day ON portal_tasks(day);
        CREATE TABLE IF NOT EXISTS cage_days(
            day TEXT PRIMARY KEY,
            mode TEXT NOT NULL CHECK(mode IN ('none','night','day','full')),
            points INTEGER NOT NULL CHECK(points >= 0),
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS cage_photos(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT NOT NULL,
            filename TEXT NOT NULL UNIQUE,
            mime TEXT NOT NULL,
            size INTEGER NOT NULL CHECK(size > 0),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS cage_photos_day ON cage_photos(day DESC, id DESC);
        """)


def toggle_task(store, day, key):
    """Marca/desmarca uma tarefa do roteirinho. Devolve True se ficou marcada."""
    day = _day(day)
    if key not in TASKS:
        raise ValueError("Tarefa desconhecida do roteirinho.")
    initialize(store)
    with store.db() as con:
        row = con.execute(
            "SELECT 1 FROM portal_tasks WHERE day=? AND task_key=?",
            (day, key)).fetchone()
        if row:
            con.execute("DELETE FROM portal_tasks WHERE day=? AND task_key=?",
                        (day, key))
            return False
        con.execute(
            "INSERT INTO portal_tasks(day,task_key,points) VALUES(?,?,?)",
            (day, key, TASKS[key][2]))
        return True


def set_cage(store, day, mode):
    """Registra o uso da gaiolinha no dia (none/night/day/full)."""
    day = _day(day)
    if mode not in CAGE_POINTS:
        raise ValueError("Escolha como foi a gaiolinha: hoje não, só à noite, "
                         "só durante o dia ou dia inteiro.")
    initialize(store)
    with store.db() as con:
        con.execute("""INSERT INTO cage_days(day,mode,points) VALUES(?,?,?)
            ON CONFLICT(day) DO UPDATE SET mode=excluded.mode,
            points=excluded.points, updated_at=CURRENT_TIMESTAMP""",
            (day, mode, CAGE_POINTS[mode]))
    return mode


def cage_for(store, day):
    day = _day(day)
    initialize(store)
    with store.db() as con:
        row = con.execute("SELECT mode FROM cage_days WHERE day=?",
                          (day,)).fetchone()
    return row["mode"] if row else "none"


def _cage_days(con):
    """Dias (date) com gaiolinha marcada, em ordem crescente."""
    days = []
    for row in con.execute(
            "SELECT day FROM cage_days WHERE mode != 'none' ORDER BY day"):
        try:
            days.append(date.fromisoformat(row["day"]))
        except ValueError:
            continue
    return days


def current_streak(store, today=None):
    """Dias seguidos de gaiolinha terminando hoje (ou ontem, se hoje ainda
    não foi marcado)."""
    today = date.today() if today is None else _parse_day(today)
    initialize(store)
    with store.db() as con:
        marked = {d for d in _cage_days(con) if d <= today}
        # "Hoje não" explícito encerra a ofensiva; hoje ainda sem marcação
        # mantém a sequência que terminou ontem.
        explicit_none = con.execute(
            "SELECT 1 FROM cage_days WHERE day=? AND mode='none'",
            (today.isoformat(),)).fetchone()
    if explicit_none:
        return 0
    if today in marked:
        cursor = today
    elif today - timedelta(days=1) in marked:
        cursor = today - timedelta(days=1)
    else:
        return 0
    streak = 0
    while cursor in marked:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _milestone_bonus(con):
    """Soma determinística: cada sequência (run) ganha o bônus de cada
    marco que ela alcança."""
    total = 0
    run = 0
    previous = None
    for day in _cage_days(con):
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        previous = day
        # Bônus entra uma única vez por sequência, no dia em que o marco
        # é atingido; somar por run inteiro daria o mesmo resultado.
        if run in MILESTONES:
            total += MILESTONES[run]
    return total


def milestone_bonus(store):
    initialize(store)
    with store.db() as con:
        return _milestone_bonus(con)


def _completed_workout_days(con):
    exists = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='workout_sessions'").fetchone()
    if not exists:
        return set()
    return {row["scheduled_for"] for row in con.execute(
        "SELECT DISTINCT scheduled_for FROM workout_sessions "
        "WHERE status='completed'")}


def total_points(store):
    """Pontos acumulados (sem perda de nível): tarefas + treino sem
    duplicar + gaiolinha + fotinho por dia + bônus de marcos."""
    initialize(store)
    with store.db() as con:
        tasks = con.execute(
            "SELECT COALESCE(SUM(points),0) AS total FROM portal_tasks "
            "WHERE task_key != 'treino'").fetchone()["total"]
        manual_training = {row["day"] for row in con.execute(
            "SELECT day FROM portal_tasks WHERE task_key='treino'")}
        training_days = manual_training | _completed_workout_days(con)
        cage = con.execute(
            "SELECT COALESCE(SUM(points),0) AS total FROM cage_days"
        ).fetchone()["total"]
        photo_days = con.execute(
            "SELECT COUNT(DISTINCT day) AS total FROM cage_photos"
        ).fetchone()["total"]
        bonus = _milestone_bonus(con)
    return (tasks + len(training_days) * TASKS["treino"][2] + cage
            + photo_days * PHOTO_POINTS + bonus)


def level_info(store):
    total = total_points(store)
    current = LEVELS[0]
    for level in LEVELS:
        if total >= level[2]:
            current = level
    following = [level for level in LEVELS if level[2] > total]
    next_threshold = following[0][2] if following else None
    return {
        "total": total,
        "level": current[0],
        "nome": current[1],
        "next_threshold": next_threshold,
        "faltam": (next_threshold - total) if next_threshold is not None else 0,
    }


# --- Álbum de fotinhos -------------------------------------------------------

def _album_dir(store):
    return Path(store.path).parent / "album"


def _photo_type(data):
    """(mime, extensão) pelos magic bytes, ou None se não for imagem aceita."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def save_photo(store, day, data):
    """Guarda uma fotinho do dia no álbum privado e registra no banco."""
    day = _day(day)
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes) or not data:
        raise ValueError("Envie uma foto para guardar no álbum.")
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("A foto pode ter no máximo 3 MiB.")
    kind = _photo_type(data)
    if kind is None:
        raise ValueError("Formato de foto não aceito. Envie JPEG, PNG ou WebP.")
    mime, extension = kind
    initialize(store)
    album = _album_dir(store)
    album.mkdir(parents=True, exist_ok=True)
    filename = uuid.uuid4().hex + extension
    path = album / filename
    path.write_bytes(data)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    try:
        with store.db() as con:
            cursor = con.execute(
                "INSERT INTO cage_photos(day,filename,mime,size) VALUES(?,?,?,?)",
                (day, filename, mime, len(data)))
            row = con.execute("SELECT * FROM cage_photos WHERE id=?",
                              (cursor.lastrowid,)).fetchone()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return dict(row)


def list_photos(store):
    initialize(store)
    with store.db() as con:
        rows = con.execute(
            "SELECT id,day,filename,mime,size,created_at FROM cage_photos "
            "ORDER BY day DESC, id DESC").fetchall()
    return [dict(row) for row in rows]


def _photo_id(value):
    if isinstance(value, bool):
        raise ValueError("Foto inválida.")
    try:
        photo_id = int(value)
    except (TypeError, ValueError):
        raise ValueError("Foto inválida.")
    if photo_id <= 0:
        raise ValueError("Foto inválida.")
    return photo_id


def _photo_row(store, photo_id):
    initialize(store)
    with store.db() as con:
        row = con.execute("SELECT * FROM cage_photos WHERE id=?",
                          (photo_id,)).fetchone()
    return dict(row) if row else None


def _safe_photo_path(store, filename):
    """Só o basename entra: nenhum caminho gravado escapa da pasta do álbum."""
    name = Path(str(filename)).name
    if not name:
        return None
    return _album_dir(store) / name


def photo_path(store, photo_id):
    """(Path, mime) da foto, ou None se não existir."""
    row = _photo_row(store, _photo_id(photo_id))
    if row is None:
        return None
    path = _safe_photo_path(store, row["filename"])
    if path is None or not path.is_file():
        return None
    return path, row["mime"]


def delete_photo(store, photo_id):
    """Remove a fotinho do álbum e do banco. False se não existir."""
    photo_id = _photo_id(photo_id)
    row = _photo_row(store, photo_id)
    if row is None:
        return False
    path = _safe_photo_path(store, row["filename"])
    if path is not None:
        path.unlink(missing_ok=True)
    with store.db() as con:
        con.execute("DELETE FROM cage_photos WHERE id=?", (photo_id,))
    return True


# --- Página de hoje ----------------------------------------------------------

def _task_form(day, key, done, note=""):
    _, label, points = TASKS[key]
    state = "feito ✓" if done else "a fazer"
    button = "Desmarcar" if done else "Marcar como feito"
    return (
        f'<form method="post" class="task{" done" if done else ""}" action="?view=home&action=task_toggle">'
        f'<input type="hidden" name="day" value="{_esc(day)}">'
        f'<input type="hidden" name="task_key" value="{_esc(key)}">'
        f'<span class="task-label">{_esc(label)} '
        f'<span class="pill pts-pill">+{points} pontos</span> '
        f'<span class="task-state">{state}</span>{note}</span>'
        f'<button class="btn secondary" type="submit">{button}</button></form>'
    )


def render_hoje(store, day=None):
    """HTML do portal do dia: gaiolinha em destaque, roteirinho, álbum,
    portinhas dos níveis e cartão de nutrição planejado. Sem JS."""
    chosen = date.today() if day is None else _parse_day(day)
    day_iso = chosen.isoformat()
    initialize(store)
    info = level_info(store)
    mode = cage_for(store, day_iso)
    streak = current_streak(store, chosen)
    bonus = milestone_bonus(store)
    photos = list_photos(store)
    with store.db() as con:
        marked = {row["task_key"] for row in con.execute(
            "SELECT task_key FROM portal_tasks WHERE day=?", (day_iso,))}
        training_done = day_iso in _completed_workout_days(con)

    if info["next_threshold"] is None:
        progress = "Você chegou ao nível mais alto. Coroa dourada, princesa!"
    else:
        progress = (f'Faltam {info["faltam"]} pontos para o próximo nível '
                    f'({info["next_threshold"]} pontos).')

    cage_options = "".join(
        '<form method="post" class="cage-option" '
        'action="?view=home&action=cage_set">'
        f'<input type="hidden" name="day" value="{_esc(day_iso)}">'
        f'<input type="hidden" name="mode" value="{_esc(key)}">'
        f'<button class="btn{" secondary" if key != mode else ""}" type="submit" '
        f'aria-pressed="{"true" if key == mode else "false"}">'
        f'{_esc(CAGE_LABELS[key])} · +{CAGE_POINTS[key]} pontos'
        f'{" ✓ marcado" if key == mode else ""}</button></form>'
        for key in ("none", "night", "day", "full")
    )

    next_milestone = next((m for m in sorted(MILESTONES) if streak < m), None)
    if streak >= min(MILESTONES):
        badge = "Selinho de sequência conquistado nesta ofensiva. 🎀"
    elif streak:
        badge = (f"Faltam {min(MILESTONES) - streak} dia(s) seguidos para o "
                 "selinho de sequência.")
    else:
        badge = "Marque a gaiolinha hoje para começar a ofensiva e ganhar o selinho."
    milestone_text = " · ".join(
        f'{days} dias: +{points} pontos{" ✓" if streak >= days else ""}'
        for days, points in sorted(MILESTONES.items()))
    next_text = (f" Próximo marco em {next_milestone - streak} dia(s) seguidos."
                 if next_milestone else " Todos os marcos desta ofensiva alcançados!")

    album_items = "".join(
        '<figure class="album-item">'
        f'<img class="album-photo" src="?view=album_photo&id={photo["id"]}" '
        f'alt="Fotinho do álbum de {_esc(photo["day"])}" loading="lazy">'
        f'<figcaption>{_esc(photo["day"])}</figcaption>'
        '<form method="post" action="?view=home&action=photo_delete">'
        f'<input type="hidden" name="id" value="{photo["id"]}">'
        f'<input type="hidden" name="day" value="{_esc(day_iso)}">'
        '<button class="btn secondary" type="submit">Remover fotinho</button>'
        '</form></figure>'
        for photo in photos
    ) or '<p class="empty">Nenhuma fotinho no álbum ainda.</p>'

    periods = [("manhã", "Manhã"), ("tarde", "Tarde"), ("noite", "Noite")]
    routine = ""
    for period, heading in periods:
        forms = ""
        for key, (task_period, _, _) in TASKS.items():
            if task_period != period:
                continue
            done = key in marked or (key == "treino" and training_done)
            note = (' <span class="muted">(marcado automaticamente pelo '
                    'treino concluído)</span>'
                    if key == "treino" and training_done else "")
            forms += _task_form(day_iso, key, done, note)
        routine += f'<h4>{heading}</h4>{forms}'
    routine += (
        '<h4>Desafio do dia</h4>'
        f'<p class="challenge">{_esc(challenge_for(chosen))}</p>'
        + _task_form(day_iso, "desafio", "desafio" in marked)
    )

    doors = ""
    for number, name, threshold, content, reward in LEVELS:
        open_door = info["total"] >= threshold
        state = ("Portinha aberta" if open_door
                 else f'Portinha fechada · faltam {threshold - info["total"]} pontos')
        current = " · você está aqui" if number == info["level"] else ""
        doors += (
            f'<article class="card door{" door-open" if open_door else " door-closed"}">'
            f'<h4>Nível {number} · {_esc(name)}{current}</h4>'
            f'<p class="muted">{state} (a partir de {threshold} pontos)</p>'
            f'<p>Conteúdo: {_esc(content)}</p>'
            f'<p>Recompensa: {_esc(reward)}</p></article>'
        )

    return (
        '<section class="hero portal-hero"><div><p class="eyebrow">Sissy Me · meu portal</p>'
        f'<h2>{greeting()}</h2>'
        f'<p class="muted">Seu roteirinho de {chosen.strftime("%d/%m/%Y")}, '
        'no seu ritmo, sem pressa e sem cobrança.</p></div>'
        f'<span class="hero-mark" aria-hidden="true">{VANITY_SVG}</span></section>'
        '<article class="card cage-card"><h3>'
        '<span class="cage-crown" aria-hidden="true">'
        '<svg viewBox="0 0 64 64"><path d="M10 42 L16 18 L28 32 L32 14 L36 32 L48 18 L54 42 Z" fill="#C9A24B"/>'
        '<rect x="10" y="42" width="44" height="7" rx="3.5" fill="#9A7A2A"/>'
        '<circle cx="32" cy="36" r="4.5" fill="#FF4F9A"/></svg></span>'
        'Gaiolinha de hoje</h3>'
        '<p class="muted">A castidade é a alma da princesinha — mas só do '
        'jeito que você quiser, sem obrigação.</p>'
        f'<div class="cage-options">{cage_options}</div>'
        f'<p><span class="streak-badge">Ofensiva: {streak} dia(s) seguidos de gaiolinha</span></p>'
        f'<p>{_esc(badge)}</p>'
        f'<p class="muted">Marcos da ofensiva: {_esc(milestone_text)}.{_esc(next_text)} '
        f'Bônus de marcos já ganhos: {bonus} pontos.</p>'
        '<h4>Fotinho da gaiolinha</h4>'
        f'<p class="muted">Vale +{PHOTO_POINTS} pontos por dia com fotinho no '
        'álbum. Ela fica só aqui, no seu espaço privado.</p>'
        '<form method="post" enctype="multipart/form-data" '
        'action="?view=home&action=cage_photo">'
        f'<input type="hidden" name="day" value="{_esc(day_iso)}">'
        '<label>Escolher fotinho<input type="file" name="photo" '
        'accept="image/jpeg,image/png,image/webp" required></label>'
        '<button class="btn" type="submit">Guardar no álbum</button></form>'
        f'<div class="album-grid">{album_items}</div></article>'
        '<article class="card level-card"><h3>'
        f'Nível {info["level"]} · {_esc(info["nome"])}</h3>'
        f'<p><strong>{info["total"]} pontos</strong> acumulados. {_esc(progress)}</p>'
        '<p class="muted">Pontos nunca fazem você perder de nível.</p></article>'
        '<article class="card"><h3>Meu roteirinho de hoje</h3>'
        f'{routine}</article>'
        '<section><h3>Portinhas dos níveis</h3>'
        f'<div class="doors">{doors}</div></section>'
        '<article class="card nutrition-card"><h3>Nutrição</h3>'
        '<p><span class="pill">Em breve</span></p>'
        '<p class="muted">O cardápio da semana está planejado e desbloqueia '
        'no nível 3 (Princesa em treino). Por enquanto é só um plano: '
        'nenhuma prescrição por aqui.</p></article>'
    )
