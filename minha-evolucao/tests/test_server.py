import json
import re
import tempfile
import threading
import unittest
from email.message import Message
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.server import ApiError, Handler, Store, get_ingress_base_path, make_handler, normalize_peer_address, strip_ingress_path


class IngressPathTests(unittest.TestCase):
    def test_ingress_base_path_is_validated(self):
        self.assertEqual(get_ingress_base_path("/api/hassio_ingress/token-._~=/"), "/api/hassio_ingress/token-._~=")
        self.assertIsNone(get_ingress_base_path("/api/hassio_ingress/"))
        self.assertIsNone(get_ingress_base_path("/api/hassio_ingress/../other"))
        self.assertIsNone(get_ingress_base_path("/api/hassio_ingress/token/other"))

    def test_proxy_path_prefix_can_be_preserved_or_stripped(self):
        base = "/api/hassio_ingress/session-token"
        self.assertEqual(strip_ingress_path(base + "/api/v1/health", base), "/api/v1/health")
        self.assertEqual(strip_ingress_path("/api/v1/health", base), "/api/v1/health")
        self.assertIsNone(strip_ingress_path("/api/hassio_ingress/other/api/v1/health", base))

    def test_ipv4_mapped_proxy_peer_is_normalized(self):
        self.assertEqual(normalize_peer_address("::ffff:172.30.32.2"), "172.30.32.2")

    def test_handler_requires_dynamic_ingress_header(self):
        handler = Handler.__new__(Handler)
        handler.client_address = ("172.30.32.2", 1234)
        handler.headers = Message()
        handler.path = "/api/v1/health"
        handler.allow_localhost = False
        self.assertIsNone(handler.route_path())
        handler.headers["X-Ingress-Path"] = "/api/hassio_ingress/session-token"
        self.assertEqual(handler.route_path(), "/api/v1/health")
        handler.path = "/api/hassio_ingress/other/api/v1/health"
        self.assertIsNone(handler.route_path())


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "curvas.db")

    def tearDown(self):
        self.temp.cleanup()

    def test_partial_measurement_calculates_ratio(self):
        row = self.store.add_measurement({"waist_cm": 70, "hips_cm": 100})
        self.assertEqual(row["waist_hip_ratio"], 0.7)
        self.assertIsNone(row["weight_kg"])

    def test_ratio_requires_both_measures(self):
        row = self.store.add_measurement({"waist_cm": 70})
        self.assertIsNone(row["waist_hip_ratio"])

    def test_empty_measurement_is_rejected(self):
        with self.assertRaises(ApiError) as err:
            self.store.add_measurement({"notes": "sem medidas"})
        self.assertEqual(err.exception.status, 400)

    def test_profile_partial_update(self):
        self.store.save_profile({"age": 34, "height_cm": 165})
        row = self.store.save_profile({"display_name": "Letícia"})
        self.assertEqual(row["display_name"], "Letícia")
        self.assertEqual(row["age"], 34)

    def test_session_sets_and_status(self):
        session = self.store.add_session({"scheduled_for": "2026-12-18", "title": "Treino A"})
        self.store.add_set(session["id"], {"exercise_name": "Elevação pélvica", "set_number": 1, "reps": 12, "resistance": 20, "rpe": 7})
        self.assertEqual(len(self.store.sets(session["id"])), 1)
        done = self.store.update_session(session["id"], {"status": "completed"})
        self.assertEqual(done["status"], "completed")
        self.assertIsNotNone(done["completed_at"])

    def test_duplicate_set_is_rejected(self):
        session = self.store.add_session({"scheduled_for": "2026-12-18", "title": "Treino A"})
        data = {"exercise_name": "Agachamento", "set_number": 1, "reps": 10}
        self.store.add_set(session["id"], data)
        with self.assertRaises(ApiError) as err:
            self.store.add_set(session["id"], data)
        self.assertEqual(err.exception.status, 409)

    def test_schedule_preferences(self):
        row = self.store.save_preferences({"sessions_per_week": 3, "days": [0, 2, 4], "preferred_time": "18:30"})
        self.assertEqual(row["days"], [0, 2, 4])
        self.assertEqual(row["preferred_time"], "18:30")

    def test_data_survives_store_recreation(self):
        path = self.store.path
        self.store.add_measurement({"weight_kg": 61.2})
        self.assertEqual(Store(path).measurements()[0]["weight_kg"], 61.2)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        store = Store(Path(cls.temp.name) / "api.db")
        cls.store = store
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, allow_localhost=True))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.temp.cleanup()

    def setUp(self):
        with self.store.db() as con:
            con.execute("DELETE FROM workout_sets")
            con.execute("DELETE FROM workout_sessions")
            con.execute("DELETE FROM measurements")

    def request(self, path, method="GET", payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        req = Request(self.base + path, data=body, method=method, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=3) as response:
                return response.status, json.loads(response.read().decode())
        except HTTPError as error:
            return error.code, json.loads(error.read().decode())

    def test_health_and_dashboard(self):
        status, health = self.request("/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        status, dashboard = self.request("/api/v1/dashboard")
        self.assertEqual(status, 200)
        self.assertIsNone(dashboard["latest_measurement"])

    def test_measurement_api(self):
        status, row = self.request("/api/v1/measurements", "POST", {"waist_cm": 68, "hips_cm": 98})
        self.assertEqual(status, 201)
        self.assertEqual(row["waist_hip_ratio"], 0.694)
        status, result = self.request("/api/v1/measurements")
        self.assertEqual(len(result["items"]), 1)

    def test_workout_api_create_sets_and_update(self):
        status, session = self.request("/api/v1/workouts", "POST", {"scheduled_for":"2026-12-18", "title":"Treino A"})
        self.assertEqual(status, 201)
        sid = session["id"]
        status, item = self.request(f"/api/v1/workouts/{sid}/sets", "POST", {"exercise_name":"Elevação pélvica", "set_number":1, "reps":12, "resistance":20, "resistance_unit":"kg"})
        self.assertEqual(status, 201)
        self.assertEqual(item["reps"], 12)
        status, result = self.request(f"/api/v1/workouts/{sid}/sets")
        self.assertEqual(len(result["items"]), 1)
        status, updated = self.request(f"/api/v1/workouts/{sid}", "PATCH", {"status":"completed"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["status"], "completed")

    def test_workout_sections_are_separate(self):
        with urlopen(self.base + "/?view=workouts&section=routine", timeout=3) as response:
            routine = response.read().decode()
        self.assertIn("Preferências semanais", routine)
        self.assertNotIn("Adicionar sessão", routine)
        with urlopen(self.base + "/?view=workouts&section=plan", timeout=3) as response:
            planning = response.read().decode()
        self.assertIn("Adicionar sessão", planning)
        self.assertNotIn("Suas sessões", planning)


    def test_guided_workouts_have_stable_primary_nav(self):
        with urlopen(self.base + "/?view=workouts", timeout=3) as response:
            page = response.read().decode()
        self.assertIn("Escolha seu treino", page)
        for key in ("A", "B", "C"):
            self.assertIn("Começar treino " + key, page)
        self.assertNotIn('aria-label="Seção Treinos"', page)
        self.assertIn("position:fixed", page)
        self.assertLess(page.index("<main>"), page.index('aria-label="Navegação principal"'))

    def test_guided_start_log_set_and_finish_using_forms(self):
        from urllib.parse import urlencode
        start = Request(
            self.base + "/?view=workouts&section=today&action=guided_start",
            data=urlencode({"plan_key":"A", "_csrf":self.csrf_for("/?view=workouts")}).encode(),
            method="POST", headers={"Content-Type":"application/x-www-form-urlencoded"},
        )
        with urlopen(start, timeout=3) as response:
            page = response.read().decode()
        self.assertIn("Glúteos e força", page)
        self.assertIn("Registrar série 1", page)
        session = self.store.sessions()[0]
        self.assertTrue(session["title"].startswith("Curvas A | "))
        sid = session["id"]
        record = Request(
            self.base + "/?view=workouts&section=active&action=guided_set",
            data=urlencode({
                "session_id":str(sid), "exercise_index":"0", "reps":"10",
                "resistance":"2", "resistance_unit":"kg",
                "_csrf":self.csrf_for(f"/?view=workouts&section=active&session_id={sid}"),
            }).encode(),
            method="POST", headers={"Content-Type":"application/x-www-form-urlencoded"},
        )
        with urlopen(record, timeout=3) as response:
            self.assertIn("1 de 8 séries", response.read().decode())
        self.assertEqual(self.store.sets(sid)[0]["exercise_name"], "Elevação pélvica")
        finish = Request(
            self.base + "/?view=workouts&section=active&action=guided_complete",
            data=urlencode({
                "session_id":str(sid),
                "_csrf":self.csrf_for(f"/?view=workouts&section=active&session_id={sid}"),
            }).encode(),
            method="POST", headers={"Content-Type":"application/x-www-form-urlencoded"},
        )
        with urlopen(finish, timeout=3) as response:
            self.assertIn("Treinos concluídos", response.read().decode())
        self.assertEqual(self.store.sessions()[0]["status"], "completed")

    def test_guided_start_reuses_existing_open_session(self):
        a = self.store.start_guided_session("B")
        b = self.store.start_guided_session("B")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(self.store.sessions()), 1)

    def test_guided_set_enforces_known_exercise_and_session_state(self):
        sid = self.store.start_guided_session("C")["id"]
        with self.assertRaises(ApiError) as err:
            self.store.add_guided_set(sid, 99, {"reps":12})
        self.assertEqual(err.exception.status, 400)
        self.assertEqual(self.store.sets(sid), [])
        self.store.update_session(sid, {"status":"completed"})
        with self.assertRaises(ApiError) as err:
            self.store.add_guided_set(sid, 0, {"reps":12})
        self.assertEqual(err.exception.status, 409)

    def test_guided_series_are_limited_for_first_phase(self):
        sid = self.store.start_guided_session("A")["id"]
        self.store.add_guided_set(sid, 0, {"reps":10})
        self.store.add_guided_set(sid, 0, {"reps":10})
        with self.assertRaises(ApiError) as err:
            self.store.add_guided_set(sid, 0, {"reps":10})
        self.assertEqual(err.exception.status, 409)

    def test_measurement_sections_are_separate(self):
        with urlopen(self.base + "/?view=body&section=history", timeout=3) as response:
            history = response.read().decode()
        self.assertIn("Histórico de avaliações", history)
        self.assertNotIn('name="waist_cm"', history)

    def csrf_for(self, path="/?view=body&section=register"):
        with urlopen(self.base + path, timeout=3) as response:
            page = response.read().decode()
        match = re.search(r'name="_csrf" value="([^"]+)"', page)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_form_post_saves_measurement(self):
        from urllib.parse import urlencode
        payload = {"measured_on":"2026-12-16", "waist_cm":"68", "hips_cm":"98", "_csrf":self.csrf_for()}
        req = Request(self.base + "/?view=body&section=register&action=measurement", data=urlencode(payload).encode(), method="POST", headers={"Content-Type":"application/x-www-form-urlencoded", "Origin": self.base})
        with urlopen(req, timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("Registro salvo.", response.read().decode())
        status, result = self.request("/api/v1/measurements")
        self.assertEqual(status, 200)
        self.assertEqual(len(result["items"]), 1)

    def test_invalid_form_preserves_entered_measurements(self):
        from urllib.parse import urlencode
        payload = {"measured_on":"2026-12-16", "waist_cm":"-1", "hips_cm":"98", "_csrf":self.csrf_for()}
        req = Request(self.base + "/?view=body&section=register&action=measurement", data=urlencode(payload).encode(), method="POST", headers={"Content-Type":"application/x-www-form-urlencoded", "Origin": self.base})
        with urlopen(req, timeout=3) as response:
            page = response.read().decode()
        self.assertIn("Erro:", page)
        self.assertIn('value="-1"', page)
        self.assertIn('value="98"', page)
        self.assertIn('class="notice error"', page)

    def test_profile_form_without_origin_header_is_accepted(self):
        from urllib.parse import urlencode
        payload = {"display_name":"Teste HA", "_csrf":self.csrf_for("/?view=home")}
        req = Request(
            self.base + "/?view=home&action=profile",
            data=urlencode(payload).encode(),
            method="POST",
            headers={"Content-Type":"application/x-www-form-urlencoded"},
        )
        with urlopen(req, timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("Registro salvo.", response.read().decode())
        self.assertEqual(self.store.profile()["display_name"], "Teste HA")

    def test_ingress_rewritten_host_does_not_reject_valid_form_token(self):
        from urllib.parse import urlencode
        payload = {"measured_on":"2026-12-17", "waist_cm":"68", "hips_cm":"98", "_csrf":self.csrf_for()}
        req = Request(
            self.base + "/?view=body&section=register&action=measurement",
            data=urlencode(payload).encode(),
            method="POST",
            headers={"Content-Type":"application/x-www-form-urlencoded", "Origin":"https://ha.example.test"},
        )
        with urlopen(req, timeout=3) as response:
            self.assertEqual(response.status, 200)
        self.assertEqual(len(self.store.measurements()), 1)

    def test_form_without_valid_csrf_token_is_rejected(self):
        from urllib.parse import urlencode
        for token in ("", "invalid-token"):
            with self.subTest(token=token):
                payload = {"measured_on":"2026-12-17", "waist_cm":"68", "_csrf":token}
                req = Request(
                    self.base + "/?view=body&section=register&action=measurement",
                    data=urlencode(payload).encode(),
                    method="POST",
                    headers={"Content-Type":"application/x-www-form-urlencoded"},
                )
                with self.assertRaises(HTTPError) as error:
                    urlopen(req, timeout=3)
                self.assertEqual(error.exception.code, 403)
        self.assertEqual(self.store.measurements(), [])

    def test_cross_origin_form_post_is_rejected(self):
        from urllib.parse import urlencode
        payload = {"measured_on":"2026-12-16", "waist_cm":"68", "hips_cm":"98"}
        req = Request(
            self.base + "/?view=body&section=register&action=measurement",
            data=urlencode(payload).encode(),
            method="POST",
            headers={"Content-Type":"application/x-www-form-urlencoded", "Origin":"https://evil.example"},
        )
        with self.assertRaises(HTTPError) as err:
            urlopen(req, timeout=3)
        self.assertEqual(err.exception.code, 403)
        self.assertEqual(self.store.measurements(), [])

    def test_cross_origin_json_api_write_is_rejected(self):
        req = Request(
            self.base + "/api/v1/measurements",
            data=json.dumps({"waist_cm":68,"hips_cm":98}).encode(),
            method="POST",
            headers={"Content-Type":"application/json", "Origin":"https://evil.example"},
        )
        with self.assertRaises(HTTPError) as err:
            urlopen(req, timeout=3)
        self.assertEqual(err.exception.code, 403)
        self.assertEqual(self.store.measurements(), [])

    def test_api_write_rejects_form_encoded_payload(self):
        from urllib.parse import urlencode
        req = Request(
            self.base + "/api/v1/measurements",
            data=urlencode({"waist_cm":"68","hips_cm":"98"}).encode(),
            method="POST",
            headers={"Content-Type":"application/x-www-form-urlencoded", "Origin":self.base},
        )
        with self.assertRaises(HTTPError) as err:
            urlopen(req, timeout=3)
        self.assertEqual(err.exception.code, 403)
        self.assertEqual(self.store.measurements(), [])

    def test_home_page_has_relative_navigation(self):
        with urlopen(self.base + "/?view=body", timeout=3) as response:
            page = response.read().decode()
        self.assertIn('href="?view=home"', page)
        self.assertIn('action="?view=body&section=register&action=measurement"', page)

    def test_invalid_json_returns_400(self):
        req = Request(self.base + "/api/v1/measurements", data=b"{", method="POST", headers={"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as err:
            urlopen(req, timeout=3)
        self.assertEqual(err.exception.code, 400)


class IngressTests(unittest.TestCase):
    def test_localhost_is_denied_outside_dev_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Store(Path(temp) / "denied.db"), allow_localhost=False))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                req = Request(f"http://127.0.0.1:{server.server_port}/api/v1/health")
                with self.assertRaises(HTTPError) as err:
                    urlopen(req, timeout=3)
                self.assertEqual(err.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
