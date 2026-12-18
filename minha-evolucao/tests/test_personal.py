"""Sissy Me 0.3.0: regressões de diário, agenda, autocuidado e guias visuais."""
import re
import tempfile
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app import personal
from app.server import Store, make_handler


class PersonalStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "data.db"
        self.store = Store(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_coach_has_distinct_exercise_poses_and_guidance(self):
        from app.coach import MOVEMENTS, POSES, exercise_guide
        self.assertEqual(len(MOVEMENTS), 10)
        for exercise, (kind, setup, action, avoid) in MOVEMENTS.items():
            with self.subTest(exercise=exercise):
                self.assertIn(kind, POSES)
                self.assertNotEqual(POSES[kind][0], POSES[kind][1])
                rendered = exercise_guide(exercise)
                self.assertIn("data-coach-timer", rendered)
                self.assertIn("Como fazer e postura", rendered)
                self.assertIn("Evite:", rendered)
                self.assertIn("svg", rendered)
                self.assertIn("data-timer-action", rendered)
                self.assertNotIn("<script>", rendered)

    def test_coach_js_is_served_locally_without_remote_calls(self):
        from app.server import coach_script, CSS
        code = coach_script()
        self.assertIn("setInterval", code)
        self.assertIn("clearInterval", code)
        self.assertIn("pagehide", code)
        self.assertNotIn("fetch(", code)
        self.assertIn("prefers-reduced-motion:reduce", CSS)

    def test_daily_flags_and_notes_survive_restart(self):
        day = "2026-12-17"
        personal.save_day(self.store, {"day":day,"feminine":"on","chastity":"on",
                                       "skin_am":"on","note":"Meu momento"})
        again = Store(self.path)
        result = personal.day_record(again, day)
        self.assertEqual(result["feminine"], 1)
        self.assertEqual(result["chastity"], 1)
        self.assertEqual(result["orgasm"], 0)
        self.assertEqual(result["skin_am"], 1)
        self.assertEqual(result["note"], "Meu momento")

    def test_day_edit_replaces_flags_without_duplicate(self):
        day = "2026-12-17"
        personal.save_day(self.store, {"day":day,"feminine":"on","chastity":"on"})
        personal.save_day(self.store, {"day":day,"skin_pm":"on"})
        result=personal.day_record(self.store, day)
        self.assertEqual(result["feminine"], 0)
        self.assertEqual(result["skin_pm"], 1)
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM personal_diary").fetchone()[0], 1)

    def test_invalid_date_and_note_are_rejected(self):
        for entry in ({"day":"2026-02-31"},{"day":"invalid"},{"day":"2026-12-17","note":"x"*501}):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                personal.save_day(self.store, entry)

    def test_hair_care_interval_and_next_due(self):
        personal.save_hair(self.store, {"day":"2026-12-17","region":"Pernas",
                                        "method":"Cera","repeat_days":"28"})
        rendered=personal.render_care(Store(self.path))
        self.assertIn("2027-01-14", rendered)
        self.assertIn("Pernas", rendered)

    def test_hair_care_rejects_invalid_values(self):
        valid={"day":"2026-12-17","region":"Pernas","method":"Cera","repeat_days":"28"}
        for patch in ({"region":"<script>alert(1)</script>"},{"method":"laser-médico"},
                      {"repeat_days":"0"},{"repeat_days":"1000"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                personal.save_hair(self.store, {**valid,**patch})

    def test_calendar_combines_real_workouts_and_care(self):
        self.store.add_session({"scheduled_for":"2026-12-17","title":"Treino A","status":"completed"})
        personal.save_day(self.store, {"day":"2026-12-17","feminine":"on","skin_am":"on"})
        personal.save_hair(self.store, {"day":"2026-12-17","region":"Pernas","method":"Cera","repeat_days":28})
        page=personal.render_calendar(self.store,2026,12)
        for css in ("cal-training","cal-feminine","cal-skin","cal-hair"):
            self.assertIn(css,page)
        self.assertIn("1 treino",page)

    def test_calendar_hides_intimacy_by_default(self):
        personal.save_day(self.store, {"day":"2026-12-17","chastity":"on","orgasm":"on"})
        self.assertNotIn("cal-private",personal.render_calendar(self.store,2026,12))
        self.assertIn("cal-private",personal.render_calendar(self.store,2026,12,private=True))

    def test_notes_are_escaped_not_executed(self):
        personal.save_day(self.store, {"day":"2026-12-17","note":"<script>alert(1)</script>"})
        page=personal.render_diary(self.store,"2026-12-17")
        self.assertNotIn("<script>",page)
        self.assertIn("&lt;script&gt;",page)

    def test_guides_are_local_and_respect_reduced_motion(self):
        for exercise in ("Elevação pélvica","Agachamento com apoio",
                         "Abdução de quadril com elástico","Passada para trás com apoio"):
            guide=personal.movement_visual(exercise)
            self.assertIn("<svg",guide)
            self.assertIn("aria-label",guide)
            self.assertNotIn("http",guide)
        from app.server import CSS
        self.assertIn("prefers-reduced-motion:reduce",CSS)

    def test_migrating_existing_database_preserves_data(self):
        self.store.add_measurement({"waist_cm":70,"hips_cm":100})
        self.store.save_profile({"display_name":"Teste"})
        personal.save_day(self.store, {"day":"2026-12-17","feminine":"on"})
        again=Store(self.path)
        self.assertEqual(again.measurements()[0]["waist_cm"],70)
        self.assertEqual(again.profile()["display_name"],"Teste")
        self.assertEqual(personal.day_record(again,"2026-12-17")["feminine"],1)


class PersonalHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.store=Store(Path(cls.temp.name)/"api.db")
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(cls.store,allow_localhost=True))
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.base=f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.temp.cleanup()

    def test_coach_asset_through_http_with_security_headers(self):
        with urlopen(self.base+"/assets/coach.js",timeout=3) as response:
            self.assertEqual(response.status,200)
            self.assertIn("javascript",response.headers["Content-Type"])
            body=response.read().decode()
            self.assertIn("data-coach-timer",body)
        with urlopen(self.base+"/?view=workouts",timeout=3) as response:
            html=response.read().decode()
            self.assertIn("script defer",html)
            self.assertIn("./assets/coach.js",html)

    def test_private_diary_form_can_save_and_calendar_can_display(self):
        with urlopen(self.base+"/?view=diary",timeout=3) as response:
            page=response.read().decode()
        token=re.search(r'name="_csrf" value="([^"]+)"',page).group(1)
        self.assertIn("Sissy Me",page)
        data=urlencode({"day":"2026-12-17","feminine":"on","_csrf":token}).encode()
        req=Request(self.base+"/?view=diary&action=diary_save",
                    data=data,headers={"Content-Type":"application/x-www-form-urlencoded"})
        with urlopen(req,timeout=3) as response:
            self.assertEqual(response.status,200)
        self.assertEqual(personal.day_record(self.store,"2026-12-17")["feminine"],1)
        with urlopen(self.base+"/?view=calendar&month=2026-12",timeout=3) as response:
            calendar=response.read().decode()
        self.assertIn("cal-feminine",calendar)

    def test_hair_form_requires_valid_csrf(self):
        req=Request(self.base+"/?view=care&action=hair_save",
                    data=urlencode({"day":"2026-12-17","region":"Pernas","method":"Cera",
                                    "repeat_days":"28"}).encode(),
                    headers={"Content-Type":"application/x-www-form-urlencoded"})
        with self.assertRaises(HTTPError) as err:
            urlopen(req,timeout=3)
        self.assertEqual(err.exception.code,403)

    def test_navigation_has_five_pages(self):
        with urlopen(self.base+"/?view=home",timeout=3) as response:
            html=response.read().decode()
        self.assertIn("?view=calendar",html)
        self.assertIn("?view=diary",html)
        self.assertIn("?view=care",html)
        self.assertIn("Treinar",html)


if __name__=="__main__":
    unittest.main()
