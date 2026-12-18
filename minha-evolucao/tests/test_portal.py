"""Sissy Me: portal da princesinha — pontos, gaiolinha, álbum e níveis.

Somente dados sintéticos em bancos temporários.
"""
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from app import portal
from app.server import Store

JPEG = b"\xff\xd8\xff\xe0" + b"foto-sintetica" * 4
PNG = b"\x89PNG\r\n\x1a\n" + b"foto-sintetica" * 4
WEBP = b"RIFF" + (20).to_bytes(4, "little") + b"WEBP" + b"foto-sintetica"


class PortalStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "data.db"
        self.store = Store(self.path)
        portal.initialize(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def cage_run(self, start, days, mode="full"):
        first = date.fromisoformat(start)
        for offset in range(days):
            portal.set_cage(self.store, (first + timedelta(days=offset)).isoformat(), mode)

    # --- tarefas e pontos ----------------------------------------------------

    def test_task_catalog_points(self):
        expected = {
            "pele_manha": 10, "maquiagem": 10, "roupa_acessorio": 15,
            "treino": 40, "hidratacao": 10, "postura_passinhos": 15,
            "pele_noite": 10, "diario_humor": 15, "preparar_roupa": 10,
            "desafio": 25,
        }
        self.assertEqual({key: value[2] for key, value in portal.TASKS.items()},
                         expected)
        self.assertEqual(portal.TASKS["pele_manha"][0], "manhã")
        self.assertEqual(portal.TASKS["treino"][0], "tarde")
        self.assertEqual(portal.TASKS["pele_noite"][0], "noite")

    def test_toggle_task_awards_and_removes_points(self):
        self.assertTrue(portal.toggle_task(self.store, "2026-12-17", "pele_manha"))
        self.assertTrue(portal.toggle_task(self.store, "2026-12-17", "desafio"))
        self.assertEqual(portal.total_points(self.store), 35)
        self.assertFalse(portal.toggle_task(self.store, "2026-12-17", "pele_manha"))
        self.assertEqual(portal.total_points(self.store), 25)
        # Outro dia é outro registro.
        self.assertTrue(portal.toggle_task(self.store, "2026-12-18", "pele_manha"))
        self.assertEqual(portal.total_points(self.store), 35)

    def test_toggle_task_rejects_invalid_day_and_key(self):
        for day, key in (("17/12/2026", "pele_manha"), ("2026-02-31", "pele_manha"),
                         ("", "pele_manha"), ("2026-12-17", "inexistente"),
                         ("2026-12-17", "")):
            with self.subTest(day=day, key=key), self.assertRaises(ValueError):
                portal.toggle_task(self.store, day, key)

    def test_challenge_rotates_by_date(self):
        self.assertGreaterEqual(len(portal.CHALLENGES), 7)
        first = date(2026, 12, 17)
        seen = {portal.challenge_for(first + timedelta(days=n))
                for n in range(len(portal.CHALLENGES))}
        self.assertEqual(seen, set(portal.CHALLENGES))
        self.assertEqual(
            portal.challenge_for(first),
            portal.challenge_for(first + timedelta(days=len(portal.CHALLENGES))))
        self.assertEqual(portal.challenge_for("2026-12-17"),
                         portal.challenge_for(first))
        with self.assertRaises(ValueError):
            portal.challenge_for("não é data")

    # --- gaiolinha: pesos, ofensiva e marcos ---------------------------------

    def test_cage_weights_and_replacement(self):
        self.assertEqual(portal.CAGE_POINTS,
                         {"none": 0, "night": 10, "day": 15, "full": 30})
        portal.set_cage(self.store, "2026-12-17", "night")
        self.assertEqual(portal.cage_for(self.store, "2026-12-17"), "night")
        self.assertEqual(portal.total_points(self.store), 10)
        # Trocar o modo substitui os pontos, não soma de novo.
        portal.set_cage(self.store, "2026-12-17", "full")
        self.assertEqual(portal.total_points(self.store), 30)
        portal.set_cage(self.store, "2026-12-17", "day")
        self.assertEqual(portal.total_points(self.store), 15)
        portal.set_cage(self.store, "2026-12-17", "none")
        self.assertEqual(portal.cage_for(self.store, "2026-12-17"), "none")
        self.assertEqual(portal.total_points(self.store), 0)
        self.assertEqual(portal.cage_for(self.store, "2026-12-18"), "none")
        with self.assertRaises(ValueError):
            portal.set_cage(self.store, "2026-12-17", "sempre")

    def test_streak_ends_today_or_yesterday_and_breaks_on_gap(self):
        self.cage_run("2026-12-14", 3)  # 14, 15, 16
        self.assertEqual(portal.current_streak(self.store, "2026-12-16"), 3)
        # Hoje ainda sem marcação: a ofensiva de ontem continua valendo.
        self.assertEqual(portal.current_streak(self.store, "2026-12-17"), 3)
        # Dois dias sem marcar: ofensiva zerada.
        self.assertEqual(portal.current_streak(self.store, "2026-12-18"), 0)
        # "Hoje não" quebra a sequência.
        portal.set_cage(self.store, "2026-12-17", "none")
        self.assertEqual(portal.current_streak(self.store, "2026-12-17"), 0)
        portal.set_cage(self.store, "2026-12-18", "night")
        self.assertEqual(portal.current_streak(self.store, "2026-12-18"), 1)

    def test_milestone_bonus_per_run(self):
        self.assertEqual(portal.MILESTONES, {3: 15, 7: 40, 14: 90, 30: 200})
        self.cage_run("2026-12-01", 2)
        self.assertEqual(portal.milestone_bonus(self.store), 0)
        self.cage_run("2026-12-03", 1)  # sequência de 3
        self.assertEqual(portal.milestone_bonus(self.store), 15)
        self.cage_run("2026-12-04", 4)  # sequência de 7: 15 + 40
        self.assertEqual(portal.milestone_bonus(self.store), 55)
        # Segunda sequência separada ganha os marcos de novo.
        self.cage_run("2026-12-10", 3)
        self.assertEqual(portal.milestone_bonus(self.store), 70)
        # Determinístico: recalcular não muda nada.
        self.assertEqual(portal.milestone_bonus(self.store), 70)

    def test_milestone_bonus_long_run(self):
        self.cage_run("2026-11-01", 30, mode="night")
        self.assertEqual(portal.milestone_bonus(self.store), 15 + 40 + 90 + 200)
        self.assertEqual(portal.current_streak(self.store, "2026-11-30"), 30)

    # --- treino sem duplicar ---------------------------------------------------

    def test_training_points_never_duplicate(self):
        # Manual + sessão concluída no mesmo dia: 40, não 80.
        portal.toggle_task(self.store, "2026-12-17", "treino")
        self.store.add_session({"scheduled_for": "2026-12-17",
                                "title": "Treino sintético", "status": "completed"})
        self.store.add_session({"scheduled_for": "2026-12-17",
                                "title": "Outro treino", "status": "completed"})
        self.assertEqual(portal.total_points(self.store), 40)
        # Sessão concluída sozinha também vale 40 naquele dia.
        self.store.add_session({"scheduled_for": "2026-12-18",
                                "title": "Treino sintético", "status": "completed"})
        self.assertEqual(portal.total_points(self.store), 80)
        # Manual sozinho vale 40; sessão apenas planejada não vale nada.
        portal.toggle_task(self.store, "2026-12-19", "treino")
        self.store.add_session({"scheduled_for": "2026-12-20",
                                "title": "Treino futuro", "status": "planned"})
        self.assertEqual(portal.total_points(self.store), 120)

    # --- níveis ----------------------------------------------------------------

    def seed_points(self, points):
        with self.store.db() as con:
            con.execute("INSERT INTO portal_tasks(day,task_key,points) "
                        "VALUES('2026-12-17','pele_manha',?)", (points,))

    def test_level_thresholds(self):
        info = portal.level_info(self.store)
        self.assertEqual(info, {"total": 0, "level": 1, "nome": "Bonequinha",
                                "next_threshold": 500, "faltam": 500})
        self.seed_points(499)
        info = portal.level_info(self.store)
        self.assertEqual((info["level"], info["faltam"]), (1, 1))

    def test_level_up_and_top_level(self):
        self.seed_points(500)
        info = portal.level_info(self.store)
        self.assertEqual(info["level"], 2)
        self.assertEqual(info["nome"], "Princesinha")
        self.assertEqual(info["next_threshold"], 1200)
        self.assertEqual(info["faltam"], 700)
        with self.store.db() as con:
            con.execute("UPDATE portal_tasks SET points=3500")
        info = portal.level_info(self.store)
        self.assertEqual(info["level"], 5)
        self.assertEqual(info["nome"], "Princesa da casa")
        self.assertIsNone(info["next_threshold"])
        self.assertEqual(info["faltam"], 0)

    def test_levels_catalog(self):
        self.assertEqual([level[2] for level in portal.LEVELS],
                         [0, 500, 1200, 2200, 3500])
        self.assertEqual([level[1] for level in portal.LEVELS],
                         ["Bonequinha", "Princesinha", "Princesa em treino",
                          "Princesa obediente", "Princesa da casa"])

    # --- fotinhos do álbum -----------------------------------------------------

    def test_photo_valid_formats_points_and_listing(self):
        photo = portal.save_photo(self.store, "2026-12-17", JPEG)
        self.assertEqual(photo["mime"], "image/jpeg")
        self.assertTrue(photo["filename"].endswith(".jpg"))
        found = portal.photo_path(self.store, photo["id"])
        self.assertIsNotNone(found)
        path, mime = found
        self.assertEqual(mime, "image/jpeg")
        self.assertEqual(path.read_bytes(), JPEG)
        self.assertEqual(path.parent, self.path.parent / "album")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        # Segunda fotinho no mesmo dia não duplica os 10 pontos.
        portal.save_photo(self.store, "2026-12-17", PNG)
        self.assertEqual(portal.total_points(self.store), 10)
        portal.save_photo(self.store, "2026-12-18", WEBP)
        self.assertEqual(portal.total_points(self.store), 20)
        photos = portal.list_photos(self.store)
        self.assertEqual([p["mime"] for p in photos],
                         ["image/webp", "image/png", "image/jpeg"])

    def test_photo_rejects_invalid_and_oversized(self):
        for data in (b"", b"isto nao e imagem", b"GIF89a" + b"x" * 20,
                     b"RIFF" + b"\x00" * 4 + b"AVI " + b"x" * 8, "texto", None):
            with self.subTest(data=repr(data)[:30]), self.assertRaises(ValueError):
                portal.save_photo(self.store, "2026-12-17", data)
        with self.assertRaises(ValueError):
            portal.save_photo(self.store, "2026-12-17",
                              b"\xff\xd8\xff" + b"0" * portal.MAX_PHOTO_BYTES)
        self.assertEqual(portal.list_photos(self.store), [])
        with self.assertRaises(ValueError):
            portal.save_photo(self.store, "data errada", JPEG)

    def test_photo_delete_removes_file_and_record(self):
        photo = portal.save_photo(self.store, "2026-12-17", JPEG)
        path, _ = portal.photo_path(self.store, photo["id"])
        self.assertTrue(portal.delete_photo(self.store, photo["id"]))
        self.assertFalse(path.exists())
        self.assertEqual(portal.list_photos(self.store), [])
        self.assertIsNone(portal.photo_path(self.store, photo["id"]))
        self.assertFalse(portal.delete_photo(self.store, photo["id"]))
        self.assertEqual(portal.total_points(self.store), 0)
        with self.assertRaises(ValueError):
            portal.delete_photo(self.store, "abc")

    def test_photo_path_blocks_traversal(self):
        outside = self.path.parent / "segredo.jpg"
        outside.write_bytes(JPEG)
        with self.store.db() as con:
            cursor = con.execute(
                "INSERT INTO cage_photos(day,filename,mime,size) VALUES(?,?,?,?)",
                ("2026-12-17", "../segredo.jpg", "image/jpeg", len(JPEG)))
            photo_id = cursor.lastrowid
        # Sem arquivo dentro do álbum, nada é servido de fora dele.
        self.assertIsNone(portal.photo_path(self.store, photo_id))
        self.assertTrue(portal.delete_photo(self.store, photo_id))
        self.assertTrue(outside.exists())

    # --- migração aditiva --------------------------------------------------------

    def test_initialize_preserves_preexisting_tables(self):
        legacy_path = Path(self.temp.name) / "legado.db"
        con = sqlite3.connect(legacy_path)
        con.execute("CREATE TABLE registro_antigo(id INTEGER PRIMARY KEY, valor TEXT)")
        con.execute("INSERT INTO registro_antigo(valor) VALUES('não apagar')")
        con.execute("CREATE TABLE personal_diary(day TEXT PRIMARY KEY, note TEXT)")
        con.execute("INSERT INTO personal_diary VALUES('2026-12-17','nota antiga')")
        con.commit()
        con.close()

        store = Store(legacy_path)
        portal.initialize(store)
        portal.initialize(store)  # idempotente
        portal.toggle_task(store, "2026-12-17", "maquiagem")
        with store.db() as con:
            self.assertEqual(con.execute(
                "SELECT valor FROM registro_antigo").fetchone()[0], "não apagar")
            self.assertEqual(con.execute(
                "SELECT note FROM personal_diary").fetchone()[0], "nota antiga")
            tables = {row[0] for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"portal_tasks", "cage_days", "cage_photos"} <= tables)
        self.assertEqual(portal.total_points(store), 10)

    # --- renderização ------------------------------------------------------------

    def test_render_hoje_has_cage_routine_doors_and_nutrition(self):
        portal.set_cage(self.store, "2026-12-17", "full")
        portal.toggle_task(self.store, "2026-12-17", "pele_manha")
        self.store.add_session({"scheduled_for": "2026-12-17",
                                "title": "Treino sintético", "status": "completed"})
        photo = portal.save_photo(self.store, "2026-12-17", JPEG)
        page = portal.render_hoje(self.store, "2026-12-17")

        self.assertIn(portal.greeting(), page)  # saudação conforme o horário
        # Gaiolinha dourada é o primeiro cartão, antes do nível.
        self.assertLess(page.index("cage-card"), page.index("level-card"))
        self.assertIn("Bonequinha", page)
        self.assertIn("pontos", page)
        # Gaiolinha em destaque, com as quatro opções.
        self.assertIn("Gaiolinha de hoje", page)
        self.assertEqual(page.count("action=cage_set"), 4)
        for mode in ("none", "night", "day", "full"):
            self.assertIn(f'name="mode" value="{mode}"', page)
        self.assertIn("Ofensiva: 1 dia(s) seguidos", page)
        self.assertIn("selinho", page.lower())
        # Fotinho e álbum.
        self.assertIn('enctype="multipart/form-data"', page)
        self.assertIn("action=cage_photo", page)
        self.assertIn('type="file" name="photo"', page)
        self.assertIn(f'class="album-photo" src="?view=album_photo&id={photo["id"]}"',
                      page)
        self.assertIn("action=photo_delete", page)
        # Roteirinho completo, desafio do dia e treino automático.
        self.assertEqual(page.count("action=task_toggle"), len(portal.TASKS))
        for heading in ("Manhã", "Tarde", "Noite", "Desafio do dia"):
            self.assertIn(heading, page)
        self.assertIn(portal.challenge_for("2026-12-17"), page)
        self.assertIn("marcado automaticamente pelo treino concluído", page)
        self.assertIn("feito ✓", page)
        # Portinhas e nutrição planejada.
        self.assertIn("Portinha aberta", page)
        self.assertIn("Portinha fechada", page)
        self.assertIn("Princesa da casa", page)
        self.assertIn("Nutrição", page)
        self.assertIn("Em breve", page)
        self.assertIn("desbloqueia", page)
        self.assertIn("nível 3", page)
        self.assertNotIn("<script", page)

    def test_render_hoje_defaults_to_today_and_escapes(self):
        page = portal.render_hoje(self.store)
        self.assertIn(date.today().strftime("%d/%m/%Y"), page)
        self.assertIn("Nenhuma fotinho no álbum ainda.", page)
        with self.assertRaises(ValueError):
            portal.render_hoje(self.store, "amanhã")

    def test_greeting_follows_time_of_day(self):
        self.assertEqual(portal.greeting(8), "Bom dia, princesinha")
        self.assertEqual(portal.greeting(15), "Boa tarde, princesinha")
        self.assertEqual(portal.greeting(21), "Boa noite, princesinha")
        self.assertEqual(portal.greeting(2), "Boa noite, princesinha")

    def test_princesa_theme_tokens_and_symbol(self):
        from app.server import BRAND_SVG, CSS, render_page
        for token in ("#FFF0F6", "#FFD9E9", "#FF4F9A", "#A4135C",
                      "#E9DEF7", "#77204B", "#C9A24B"):
            self.assertIn(token, CSS)
        self.assertIn("border-radius:999px", CSS)  # botões/nav em cápsula
        self.assertIn("prefers-reduced-motion:reduce", CSS)
        self.assertNotIn("#f7f1f4", CSS)  # base antiga discreta saiu
        page = render_page(self.store, "home")
        self.assertIn("brand-mark", page)
        self.assertIn(BRAND_SVG, page)  # laço + coração + coroa em SVG local
        self.assertNotIn("✿", page)  # flor genérica saiu
        self.assertNotIn("http://", page.replace("http://www.w3.org", ""))
        self.assertNotIn("https://", page)  # sem dependência externa (offline)


class ScriptModeIngressSmokeTests(unittest.TestCase):
    def test_home_serves_hero_when_loaded_as_top_level_module(self):
        # Runtime uses python /app/server.py rather than importing app.server.
        app_dir = Path(__file__).resolve().parents[1] / "app"
        code = """
import sys, threading, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import server

assert not server.__package__
with TemporaryDirectory() as directory:
    store = server.Store(Path(directory) / "smoke.db")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(store, True))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{httpd.server_port}/"
        with urllib.request.urlopen(url, timeout=5) as response:
            assert response.status == 200
            html = response.read().decode()
            assert 'class="hero-mark"' in html and server.VANITY_SVG in html
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
"""
        result = subprocess.run([sys.executable, "-c", code], cwd=app_dir,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
