import unittest
from atlas_equivalence import ALTERNATIVES,exact_unavailable
from atlas_policy import ATLAS_NATIVE
class AtlasEquivalenceTests(unittest.TestCase):
    def test_actual_names_and_catalog_scope(self):
        self.assertTrue(all(set(a)<=ATLAS_NATIVE for a,_ in ALTERNATIVES.values()))
        p='awfah-content-generate-content'
        result=exact_unavailable('atlas.'+p,{'awfah-posts-wp-get-post':object()})
        self.assertEqual(result['tools'],[])
        self.assertEqual(result['availability']['alternatives'],['atlas.awfah-posts-wp-get-post'])
    def test_never_override_available_or_disclose_denied_route(self):
        p='awfah-users-wp-add-user'
        self.assertIsNone(exact_unavailable('atlas '+p,{p:1}))
        self.assertIsNone(exact_unavailable('atlas '+p,{}))
        self.assertIsNone(exact_unavailable('atlas user',{'awfah-posts-wp-get-post':1}))
    def test_missing_conditional_returns_exact_status(self):
        p='awfah-plugins-update-plugin'
        r=exact_unavailable(p,{'awfah-plugins-list-plugins':1})
        self.assertEqual(r['availability']['status'],'not_available')
        self.assertEqual(r['availability']['alternatives'],[])
