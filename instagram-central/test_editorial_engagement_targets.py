import json
from tempfile import TemporaryDirectory
from unittest import TestCase

from editorial_core import EditorialStore
from editorial_engagement_targets import Published, published_targets


class PublishedTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = EditorialStore(temp.name)

    def add(self, number, *, account="100", at=None, remote_at=None, state="published"):
        post_id = f"{number:032x}"
        with self.store._tx() as db:
            db.execute("""INSERT INTO posts
                (id,format,caption,created_at,state,publication_phase,remote_id,
                 publication_account_id,remote_details)
                VALUES (?,'carousel','',1000,?,'done',?,?,?)""",
                (post_id, state, str(number), account, json.dumps({"timestamp": remote_at})))
            if at is not None:
                db.execute("INSERT INTO audit(post_id,event,at) VALUES (?,'publication_published',?)",
                           (post_id, at))
        return post_id

    def targets(self, **kwargs):
        return published_targets(self.store, "100", start=900, now=1200, **kwargs)

    def test_uses_receipt_not_creation_date_or_account_guess(self):
        eligible = self.add(1, at=1100)
        self.add(2, account="200", at=1150)
        self.add(3)
        self.add(4, at=850)
        self.add(5, at=1050, state="scheduled")
        self.assertEqual(self.targets(), (Published(eligible, "1", "carousel", 1100),))

    def test_meta_date_overrides_late_receipt_and_checks_bounds(self):
        self.add(1, at=1050, remote_at=800)
        imported = self.add(2, remote_at=1090)
        self.add(3, remote_at=1201)
        self.assertEqual(self.targets(post_id=imported),
                         (Published(imported, "2", "carousel", 1090),))
        self.assertEqual(self.targets(remote_id="1"), ())
        self.assertEqual(len(self.targets()), 1)

    def test_permalink_comes_from_the_publication_receipt_only(self):
        good = self.add(1, at=1100)
        bad = self.add(2, at=1100)
        with self.store._tx() as db:
            db.execute("UPDATE posts SET remote_details=? WHERE id=?",
                       (json.dumps({"permalink": "https://www.instagram.com/p/DgyIALVDDwC/"}), good))
            db.execute("UPDATE posts SET remote_details=? WHERE id=?",
                       (json.dumps({"permalink": "https://attacker.invalid/p/x/"}), bad))
        found = {row.post_id: row for row in self.targets()}
        self.assertEqual(found[good].permalink,
                         "https://www.instagram.com/p/DgyIALVDDwC/")
        self.assertIsNone(found[bad].permalink)

    def test_pending_remote_deletion_removes_target(self):
        post = self.add(1, at=1000)
        with self.store._tx() as db:
            db.execute("""INSERT INTO remote_deletions
                (post_id,remote_id,account_id,version,operation,status,attempted_at)
                VALUES (?,'1','100',1,'op','unknown',1100)""", (post,))
        self.assertEqual(self.targets(), ())
