"""Regressions for health/log version sourced from the packaged manifest."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import test_http as contracts


class ManifestVersion(TestCase):
    def test_published_version_is_taken_from_the_top_level_manifest(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text('version: "0.1.77-rc.1"\noptions:\n  version: "1.0.0"\n',
                            encoding="utf-8")
            self.assertEqual(contracts.server.manifest_version(path), "0.1.77-rc.1")

    def test_missing_and_ambiguous_manifests_do_not_report_a_fake_version(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            self.assertEqual(contracts.server.manifest_version(path), "unknown")
            path.write_text('version: "1.0.0"\nversion: "2.0.0"\n', encoding="utf-8")
            self.assertEqual(contracts.server.manifest_version(path), "unknown")
