from odoo import Command
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestWebsiteForm(TransactionCase):

    def test_restricted_partner_image_edition(self):
        """
        A partner's description being edited by an Admin/Designer via the website will add
        attributes to images that will not be sanitized. We check that it does not prevent
        the partner from editing their description
        """
        partner = self.env['res.partner'].create({
            'name': 'Restricted Partner',
        })
        partner.user_id = self.env['res.users'].create({
            'name': 'Restricted Partner',
            'login': 'rp',
            'email': 'rp@user.com',
            'group_ids': [
                Command.set([self.env.ref('website.group_website_restricted_editor').id]),
                Command.set([self.env.ref('base.group_partner_manager').id]),
            ],
        })
        admin = self.env['res.users'].create({
            'name': 'Admin',
            'login': 'a',
            'email': 'a@user.com',
            'group_ids': [
                Command.set([self.env.ref('base.group_system').id]),
            ],
        })

        partner = partner.with_user(partner.user_id)
        partner.website_description = """<div data-oe-version="2.0">
            <img src="/some/src.jpeg" data-attachment-id="505" class="img img-fluid o_we_custom_image">
        </div>
        """
        # The partner can edit their description
        new_description = """<div data-oe-version="2.0">
            <img src="/some/src.jpeg" data-attachment-id="505" class="img img-fluid o_we_custom_image">
        </div>
        <div>a</div>
        """
        partner.website_description = new_description
        self.assertEqual(partner.website_description, new_description)

        # Editing an html field through the website editor will add src.translate to all images
        partner = partner.with_user(admin)
        partner.website_description = """<div data-oe-version="2.0">
            <img src="/some/src.jpeg" src.translate="/some/src.jpeg" data-attachment-id="505" class="img img-fluid o_we_custom_image">
        </div>
        <div>a</div>
        """

        # The partner should still be able to edit their description
        partner = partner.with_user(partner.user_id)
        new_description = """<div data-oe-version="2.0">
            <img src="/some/src.jpeg" src.translate="/some/src.jpeg" data-attachment-id="505" class="img img-fluid o_we_custom_image">
        </div>
        <div>not 'a' anymore</div>
        """
        partner.website_description = new_description
        self.assertEqual(partner.website_description, new_description)
