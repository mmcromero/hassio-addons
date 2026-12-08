"""Focused tests for the shared editorial authorization contract."""
import unittest

from editorial_access import Action, Agent, Grant, User, may_act


class EditorialAccessTests(unittest.TestCase):
    def setUp(self):
        self.owner = User("owner", owner=True)
        self.partner = User("partner")
        self.grants = (Grant("tudoe3d", frozenset({
            Action.VIEW, Action.CREATE, Action.EDIT, Action.APPROVE,
        })),)

    def test_scope_and_direct_lookup_use_same_authority(self):
        for action in (Action.VIEW, Action.CREATE, Action.EDIT, Action.APPROVE):
            self.assertTrue(may_act(self.partner, action, "tudoe3d", self.grants))
            self.assertFalse(may_act(self.partner, action, "umdoislab", self.grants))
            self.assertFalse(may_act(self.partner, action, None, self.grants))

    def test_only_human_owner_manages_access(self):
        self.assertTrue(may_act(self.owner, Action.MANAGE_ACCESS, None))
        global_grant = (Grant(None, frozenset(Action)),)
        self.assertFalse(may_act(self.partner, Action.MANAGE_ACCESS, None, global_grant))
        self.assertFalse(may_act(self.owner, Action.MANAGE_ACCESS, None,
                                 agent=Agent("a", "owner", approve_and_publish=True)))

    def test_agent_switch_applies_even_to_owner(self):
        for action in (Action.APPROVE, Action.PUBLISH):
            self.assertFalse(may_act(self.owner, action, "umdoislab", agent=Agent("a", "owner")))
            self.assertTrue(may_act(self.owner, action, "umdoislab",
                                    agent=Agent("a", "owner", approve_and_publish=True)))

    def test_switch_does_not_expand_agent_scope_or_user_permissions(self):
        agent = Agent("a", "partner", approve_and_publish=True)
        self.assertTrue(may_act(self.partner, Action.APPROVE, "tudoe3d", self.grants, agent=agent))
        self.assertFalse(may_act(self.partner, Action.PUBLISH, "tudoe3d", self.grants, agent=agent))
        self.assertFalse(may_act(self.partner, Action.APPROVE, "umdoislab", self.grants, agent=agent))
        publish = Grant("tudoe3d", frozenset({Action.PUBLISH}))
        self.assertTrue(may_act(self.partner, Action.PUBLISH, "tudoe3d",
                                self.grants + (publish,), agent=agent))

    def test_revocation_and_mismatched_identity(self):
        for user, agent in (
            (User("partner", active=False), Agent("a", "partner")),
            (self.partner, Agent("a", "partner", active=False)),
            (self.partner, Agent("a", "owner")),
        ):
            self.assertFalse(may_act(user, Action.VIEW, "tudoe3d", self.grants, agent=agent))


if __name__ == "__main__":
    unittest.main()
