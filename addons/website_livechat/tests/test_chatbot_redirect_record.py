# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import ValidationError
from odoo.tests import new_test_user, tagged, TransactionCase

from odoo.addons.mail.tools.discuss import Store


@tagged("post_install", "-at_install")
class TestChatbotRedirectRecord(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.page = cls.env["website.page"].create({
            "name": "Chatbot Target",
            "url": "/chatbot-target",
            "type": "qweb",
            "arch": "<div/>",
            "is_published": True,
        })
        script = cls.env["chatbot.script"].create({"title": "Redirect Bot"})
        manager = new_test_user(cls.env, "livechat_manager", "im_livechat.im_livechat_group_manager")
        cls.env = cls.env(user=manager)
        step = cls.env["chatbot.script.step"].create({
            "chatbot_script_id": script.id,
            "message": "<p>Where to?</p>",
            "step_type": "question_selection",
        })
        cls.answer = cls.env["chatbot.script.answer"].create({
            "name": "Take me there",
            "script_step_id": step.id,
            "redirect_record_ref": f"website.page,{cls.page.id}",
        })

    def test_selection_only_searchable_models(self):
        models = dict(self.env["chatbot.script.answer"]._selection_redirect_record_ref())
        self.assertIn("website.page", models)
        self.assertNotIn("website.searchable.mixin", models)  # abstract
        self.assertNotIn("res.partner", models)  # not searchable
        self.assertNotIn("website.controller.page", models)  # no own website_url

    def test_redirect_link_follows_record(self):
        base_url = self.page.get_base_url()
        self.answer.redirect_link = "/fallback"
        data = Store().add(self.answer, "_store_script_answer_fields")._build_result()
        self.assertEqual(data["chatbot.script.answer"][0]["redirect_link"], f"{base_url}/chatbot-target")
        self.page.url = "/chatbot-target-renamed"
        self.assertEqual(self.answer._get_redirect_link(), f"{base_url}/chatbot-target-renamed")
        self.answer.redirect_record_ref = False
        self.assertEqual(self.answer._get_redirect_link(), "/fallback")

    def test_redirect_link_website(self):
        # the livechat may run on a non-Odoo site or on another website: the link must be absolute
        website_a = self.env["website"].sudo().create({"name": "Website A", "domain": "https://a.example.com"})
        website_b = self.env["website"].sudo().create({"name": "Website B", "domain": "https://b.example.com"})
        answer_on_b = self.answer.with_context(host_id=website_b.id)
        # shared record: the visitor's website
        self.assertEqual(answer_on_b._get_redirect_link(), "https://b.example.com/chatbot-target")
        # website-specific record: its own website
        self.page.website_id = website_a
        self.assertEqual(answer_on_b._get_redirect_link(), "https://a.example.com/chatbot-target")

    def test_redirect_generic_page_edited_on_website(self):
        website = self.env["website"].sudo().create({"name": "Website", "domain": "https://example.com"})
        # editing a generic page on a website copies it, the generic page is no longer reachable there
        self.page.with_context(website_id=website.id).arch = "<div>edited</div>"
        website_page = self.page.search([("key", "=", self.page.key), ("website_id", "=", website.id)])
        website_page.url = "/chatbot-target-renamed"
        answer = self.answer.with_context(host_id=website.id)
        self.assertEqual(answer._get_redirect_link(), "https://example.com/chatbot-target-renamed")
        website_page.is_published = False
        self.assertIn("is unpublished", answer.chatbot_script_id.redirect_record_warning)
        self.assertFalse(self.answer.chatbot_script_id.redirect_record_warning)

    def test_redirect_link_stale_reference(self):
        self.answer.redirect_link = "/fallback"
        # deleted outside the ORM, e.g. an upgrade script deleting the view in SQL, the page goes with it by FK cascade
        self.env.flush_all()
        self.env.cr.execute("DELETE FROM ir_ui_view WHERE id = %s", [self.page.view_id.id])
        self.env.invalidate_all()
        self.assertEqual(self.answer._get_redirect_link(), "/fallback")
        # model without website fields, e.g. website_sale uninstalled: product.template stays, without its website fields
        self.env.cr.execute(
            "UPDATE chatbot_script_answer SET redirect_record_ref = %s WHERE id = %s",
            [f"res.country,{self.env.ref('base.be').id}", self.answer.id],
        )
        self.env.invalidate_all()
        self.assertEqual(self.answer._get_redirect_link(), "/fallback")

    def test_redirect_record_warning(self):
        # the reference is kept: the chatbot manager is warned, the visitor gets the redirect link instead
        script = self.answer.chatbot_script_id
        self.answer.redirect_link = "/fallback"
        self.assertFalse(script.redirect_record_warning)
        for break_redirect, warning in [
            (lambda: self.page.write({"is_published": False}), 'Page "Chatbot Target" is unpublished'),
            (self.page.action_archive, 'Page "Chatbot Target" is archived'),
            (self.page.unlink, "Page was deleted"),
        ]:
            break_redirect()
            script.invalidate_recordset(["redirect_record_warning"])  # not stored: recomputed on each request
            self.assertIn(warning, script.redirect_record_warning)
            self.assertEqual(self.answer._get_redirect_link(), "/fallback")

    def test_select_unpublished_record(self):
        unpublished_page = self.env["website.page"].sudo().create({
            "name": "Unpublished Target",
            "url": "/chatbot-unpublished-target",
            "type": "qweb",
            "arch": "<div/>",
            "is_published": False,
        })
        with self.assertRaisesRegex(ValidationError, "Unpublished Target"):
            self.answer.redirect_record_ref = unpublished_page

    def test_unlink_linked_model(self):
        model = self.env["ir.model"].sudo().create({"name": "Chatbot Target", "model": "x_chatbot_target"})
        record = self.env[model.model].sudo().create({"x_name": "Target"})
        other_answer = self.answer.copy()
        # a manual model cannot be selected as it has no website page, bypass the selection
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE chatbot_script_answer SET redirect_record_ref = %s WHERE id = %s",
            [f"{model.model},{record.id}", self.answer.id],
        )
        self.env.invalidate_all()
        self.assertEqual(self.answer.redirect_record_ref, record)
        model.unlink()
        self.assertFalse(self.answer.redirect_record_ref)
        self.assertEqual(other_answer.redirect_record_ref, self.page)
