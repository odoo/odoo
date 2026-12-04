# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.mail.tests.common import MailCommon
from odoo.addons.mail.tools.discuss import Store
from odoo.tests import tagged

PNG_1PX = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z9DwHwAGBQKA3H7sNwAAAABJRU5ErkJggg=="
)


@tagged("post_install", "-at_install")
class TestDiscussCallBackground(MailCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._create_portal_user()
        cls.company_other = cls.env["res.company"].create({"name": "Other Company"})
        Background = cls.env["discuss.call.background"]
        cls.background_company = Background.create(
            {"name": "Office", "image": PNG_1PX, "company_id": cls.company_admin.id},
        )
        cls.background_shared = Background.create(
            {"name": "Beach", "image": PNG_1PX, "company_id": False},
        )
        cls.background_other = Background.create(
            {"name": "Other office", "image": PNG_1PX, "company_id": cls.company_other.id},
        )
        cls.background_archived = Background.create(
            {"name": "Old office", "image": PNG_1PX, "company_id": False, "active": False},
        )

    def _get_store_call_backgrounds(self, user):
        store = Store()
        store.add_global_values(user.with_user(user)._store_init_global_fields)
        return store.as_dict()["Store"].get("call_backgrounds")

    def test_store_call_backgrounds_sent_to_internal_users_only(self):
        backgrounds = self._get_store_call_backgrounds(self.user_employee)
        self.assertEqual([b["id"] for b in backgrounds], [
            self.background_company.id, self.background_shared.id,
        ])
        self.assertIsNone(self._get_store_call_backgrounds(self.user_portal))

    def test_store_call_backgrounds_of_current_company(self):
        self.user_employee.company_ids |= self.company_other
        backgrounds = self.env["discuss.call.background"].with_user(self.user_employee)
        names = [b["name"] for b in backgrounds._get_store_data()]
        self.assertEqual(names, ["Office", "Beach"])
        names = [
            b["name"]
            for b in backgrounds.with_company(self.company_other)._get_store_data()
        ]
        self.assertEqual(names, ["Beach", "Other office"])
        data = backgrounds._get_store_data()[0]
        self.assertTrue(
            data["url"].startswith(
                f"/web/image/discuss.call.background/{self.background_company.id}/image?unique="
            )
        )

    def test_call_backgrounds_access(self):
        Background = self.env["discuss.call.background"]
        self.assertFalse(Background.with_user(self.user_employee).has_access("write"))
        self.assertTrue(Background.with_user(self.user_employee).has_access("read"))
        self.assertFalse(Background.with_user(self.user_portal).has_access("read"))
        self.assertTrue(Background.with_user(self.user_admin).has_access("create"))
