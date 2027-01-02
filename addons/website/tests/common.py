# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.fields import Command
from odoo.tests import HttpCase


class HttpCaseWithWebsiteUser(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.ref("base.main_company")
        country = cls.env.ref("base.us")
        state = cls.env["res.country.state"].search([("code", "=", "NY")], limit=1)
        partner_vals = {
            "name": "Rafe Restricted",
            "company_id": company.id,
            "street": "725 5th Ave",
            "city": "New York",
            "state_id": state.id if state else False,
            "zip": "10022",
            "country_id": country.id,
            "tz": "America/New_York",
            "email": "rafe.cameron23@example.com",
            "phone": "+1(492)-563-3759",
        }
        cls.partner_website_user = cls.env["res.partner"].create(partner_vals)
        cls.user_website_user = cls.env["res.users"].create({
            "partner_id": cls.partner_website_user.id,
            "login": "website_user",
            "password": "website_user",
            "signature": "<span>-- <br/>+Mr Restricted</span>",
            "company_id": company.id,
            "image_1920": cls.file_read("website/static/src/img/user-restricted-image.png"),
            "group_ids": [
                Command.unlink(cls.env.ref("website.group_website_designer").id),
                Command.link(cls.env.ref("website.group_website_restricted_editor").id),
                Command.link(cls.env.ref("base.group_user").id),
            ],
        })


def set_url_code(lang, url_code=None):
    """
    Set the URL code of a language, by default the short form of its code.
    Tests use it for the URLs they expect (/fr for French), but another language
    may already hold that code depending on the installed languages. That
    language gets its full code as URL code instead.

    :param lang: the ``res.lang`` record to give the URL code to
    :param url_code: the URL code to assign to lang, short code by default
    """
    lang = lang.sudo()
    url_code = url_code or lang.code.split('_')[0]
    holder = lang.with_context(active_test=False).search([('url_code', '=', url_code), ('id', '!=', lang.id)])
    holder.url_code = holder.code
    lang.url_code = url_code


class HttpCaseMobileFilters(HttpCase):
    """ Read the mobile filters panel of a page (``website.filters_offcanvas``)
    and follow its links, as its interaction does. """

    def _get_mobile_filters(self, url):
        """ Return the filters panel of the page at ``url``.

        :return: dict with ``active`` whether filters are active, ``count`` the
            number of results, ``clear_url``, ``sections`` the options of each
            section title by label, each option being a dict with ``checked``
            and ``url``, and ``page`` the text of the page but the panel
        """
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        page = html.fromstring(response.content)
        [panel] = page.xpath("//*[hasclass('o_website_filters_offcanvas')]")
        [toggler] = page.xpath(f"//*[@data-bs-target='#{panel.get('id')}']")
        [clear] = panel.xpath(".//button[@data-filter-url]")
        filters = {
            'active': bool(toggler.xpath(".//*[hasclass('bg-danger')]")),
            'count': int(panel.xpath(".//button[hasclass('btn-primary')]/span")[0].text),
            'clear_url': clear.get('data-filter-url'),
            'sections': {
                section.xpath("string(.//button[hasclass('accordion-button')])").strip(): {
                    option.xpath("string(.//label)").strip(): {
                        'checked': bool(option.xpath(".//input[@checked]")),
                        'url': option.xpath(".//input/@data-filter-url")[0],
                    } for option in section.xpath(".//li")
                } for section in panel.xpath(".//*[hasclass('accordion-item')]")
            },
        }
        panel.getparent().remove(panel)
        filters['page'] = page.text_content()
        return filters

    def _check_mobile_filter(self, url):
        """ Check on the page at ``url`` that the option "Mobile Filter Option"
        lists the record "Mobile Filter Match" but not "Mobile Filter Other",
        and that clearing the filters lists both again. """
        def find_option(filters):
            [option] = [
                options['Mobile Filter Option'] for options in filters['sections'].values()
                if 'Mobile Filter Option' in options
            ]
            return option

        filters = self._get_mobile_filters(url)
        self.assertFalse(filters['active'])
        filters = self._get_mobile_filters(find_option(filters)['url'])
        self.assertTrue(find_option(filters)['checked'])
        self.assertTrue(filters['active'])
        self.assertEqual(filters['count'], 1)
        self.assertIn('Mobile Filter Match', filters['page'])
        self.assertNotIn('Mobile Filter Other', filters['page'])
        filters = self._get_mobile_filters(filters['clear_url'])
        self.assertFalse(filters['active'])
        self.assertIn('Mobile Filter Match', filters['page'])
        self.assertIn('Mobile Filter Other', filters['page'])
