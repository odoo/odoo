# Part of Odoo. See LICENSE file for full copyright and licensing details.

from urllib.parse import urlparse

from odoo.addons.website.tests.common import set_url_code
from odoo.tests import HttpCase, tagged


@tagged('-at_install', 'post_install')
class TestPartnerDetailRedirect(HttpCase):
    """ /partners/<partner_id> canonicalises a stale slug. The redirect must be
    a permanent 301 (not the 303 default) and must keep the language prefix, so
    that /<lang>/partners/<wrong-slug> lands on /<lang>/partners/<real-slug>. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Xetechs SA',
            'is_company': True,
            'website_published': True,
        })
        cls.slug = cls.env['ir.http']._slug(cls.partner)

        # Simulate a multi-lang website without loading translations.
        cls.website = cls.env.ref('base.default_website')
        cls.lang_fr = cls.env['res.lang']._activate_lang('fr_FR')
        set_url_code(cls.lang_fr)
        cls.website.language_ids = cls.env.ref('base.lang_en') + cls.lang_fr
        cls.website.default_lang_id = cls.env.ref('base.lang_en')

    def test_stale_slug_redirects_301(self):
        # A bare id is a stale slug: it must redirect permanently to the real one.
        res = self.url_open('/partners/%s' % self.partner.id, allow_redirects=False)
        self.assertEqual(res.status_code, 301, "Stale slug must redirect with a permanent 301, not a temporary 303.")
        self.assertURLEqual(urlparse(res.headers['Location']).path, '/partners/%s' % self.slug)

    def test_stale_slug_keeps_lang_prefix(self):
        # The language prefix of the requested URL must survive the redirect.
        res = self.url_open('/fr/partners/%s' % self.partner.id, allow_redirects=False)
        self.assertEqual(res.status_code, 301)
        self.assertURLEqual(urlparse(res.headers['Location']).path, '/fr/partners/%s' % self.slug)
