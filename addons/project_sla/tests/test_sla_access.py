from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestSlaAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env,
            login="sla_manager",
            groups="project.group_project_manager",
        )
        cls.project_user = new_test_user(
            cls.env,
            login="sla_user",
            groups="project.group_project_user",
        )
        cls.portal_user = new_test_user(
            cls.env,
            login="sla_portal",
            groups="base.group_portal",
        )

        cls.policy = cls.env["project.sla"].create(
            {
                "name": "Policy A",
                "resolution_hours": 8.0,
            }
        )
        cls.project = cls.env["project.project"].create({"name": "SLA Test Project"})
        cls.task = cls.env["project.task"].create(
            {
                "name": "SLA Test Task",
                "project_id": cls.project.id,
            }
        )

    def test_manager_full_crud(self):
        sla = (
            self.env["project.sla"]
            .with_user(self.manager)
            .create({"name": "Mgr policy"})
        )
        sla.write({"name": "Mgr policy renamed"})
        self.assertEqual(sla.name, "Mgr policy renamed")
        sla.unlink()

    def test_project_user_can_read_only(self):
        policy = self.policy.with_user(self.project_user)
        self.assertEqual(policy.name, "Policy A")
        with self.assertRaises(AccessError):
            policy.write({"name": "Hacked"})
        with self.assertRaises(AccessError):
            self.env["project.sla"].with_user(self.project_user).create(
                {"name": "Nope"}
            )
        with self.assertRaises(AccessError):
            policy.unlink()

    def test_portal_user_has_no_access_to_policies(self):
        with self.assertRaises(AccessError):
            self.policy.with_user(self.portal_user).read(["name"])
        with self.assertRaises(AccessError):
            self.env["project.sla"].with_user(self.portal_user).search([])

    SLA_FIELDS = [
        "sla_id",
        "sla_first_response_deadline",
        "sla_resolution_deadline",
        "sla_first_response_date",
        "sla_status",
    ]

    def test_portal_user_cannot_see_sla_fields(self):
        visible = (
            self.env["project.task"]
            .with_user(self.portal_user)
            .fields_get(self.SLA_FIELDS)
        )
        self.assertFalse(visible, "Portal users must not see any SLA field.")

    def test_project_user_sees_sla_fields(self):
        visible = (
            self.env["project.task"]
            .with_user(self.project_user)
            .fields_get(self.SLA_FIELDS)
        )
        self.assertEqual(set(visible), set(self.SLA_FIELDS))

    def test_project_user_can_read_matched_policy_name_from_task(self):
        task = self.task.with_user(self.project_user)
        self.assertEqual(task.sla_id.name, "Policy A")
