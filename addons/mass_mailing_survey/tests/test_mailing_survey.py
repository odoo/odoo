# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.mass_mailing.tests.common import MassMailCommon
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger


@tagged('mass_mailing_survey', 'post_install', '-at_install')
class TestMailingSurvey(MassMailCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._create_mailing_list()
        cls.test_contact = cls.mailing_list_1.contact_ids[0]

        cls.test_survey = cls.env['survey.survey'].create({
            'access_mode': 'public',
            'question_and_page_ids': [(0, 0, {'title': 'Comments', 'question_type': 'text_box'})],
            'title': 'Customer Satisfaction',
        })
        cls.test_mailing = cls.env['mailing.mailing'].create({
            'body_html': f"""<p>
                <a id="survey" href="{cls.test_survey.get_start_url()}">Take our survey</a>
                <a id="url" href="https://www.example.com/foo/bar">Other link</a>
            </p>""",
            'contact_list_ids': [(4, cls.mailing_list_1.id)],
            'mailing_model_id': cls.env['ir.model']._get_id('mailing.list'),
            'mailing_type': 'mail',
            'subject': 'TestMailing with Survey',
        })

    @mute_logger('odoo.addons.mail.models.mail_mail', 'odoo.addons.mass_mailing.models.mailing')
    def setUp(self):
        super().setUp()
        with self.mock_mail_gateway(mail_unlink_sent=False):
            self.test_mailing.action_send_mail()
        mail = self._find_mail_mail_wrecord(self.test_contact)
        self.survey_code = self._get_code_from_short_url(self._get_href_from_anchor_id(mail.body, 'survey'))

    def test_link_tracker_title(self):
        """Local survey links are titled after the survey, other links keep the default title."""
        self.assertEqual(self.survey_code.link_id.title, 'Customer Satisfaction')
        base_url = self.test_survey.get_base_url()
        token = self.test_survey.access_token
        for url, title in [
            (f'{base_url}/survey/start/{token}/', 'Customer Satisfaction'),  # trailing slash
            (f'https://other.example.com/survey/start/{token}', 'Test_TITLE'),  # other website
            (f'{base_url}/survey/start/unknown-token', 'Test_TITLE'),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.env['link.tracker']._get_title_from_url(url), title)
