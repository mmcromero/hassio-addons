from unittest import TestCase
from editorial_engagement_targets import Published
from editorial_engagement_ui import render


class EngagementUITests(TestCase):
    def test_selector_uses_escaped_labels_and_local_ids_only(self):
        post = Published("a"*32, "1234567890", "carousel", 1796936400, "<b>Porta Beck</b>")
        page = render({"account_path": "/accounts/marca", "business_id": "marca"}, [post])
        self.assertIn('data-endpoint="/accounts/marca/panel/insights/data"', page)
        self.assertIn("Conta inteira", page)
        self.assertIn("Atualizar agora", page)
        self.assertIn("&lt;b&gt;Porta Beck&lt;/b&gt;", page)
        self.assertNotIn("1234567890", page)
        self.assertIn('value="' + "a"*32 + '"', page)

    def test_prototype_sections_have_mount_points(self):
        page = render({"account_path": "/accounts/marca", "business_id": "marca"}, [])
        for mount in ("data-engagement-post", "data-engagement-readings",
                      "data-engagement-first-hour", "data-engagement-breakdowns",
                      "data-engagement-demographics"):
            self.assertIn(mount, page)
        self.assertIn('id="primeira-hora"', page)
