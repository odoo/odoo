# Part of Odoo. See LICENSE file for full copyright and licensing details.

from urllib.parse import parse_qsl, urlencode, urlsplit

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
        self.mailing_trace = mail.mailing_trace_ids
        self.survey_code = self._get_code_from_short_url(self._get_href_from_anchor_id(mail.body, 'survey'))
        self.sent_body = self._find_sent_email_wemail(self.test_contact.email)['body']
        self.survey_token = self.test_mailing._generate_mailing_survey_token(self.mailing_trace.id)
        self.utm_reference = f'mailing.mailing,{self.test_mailing.id}'

    def _click_sent_survey_link(self):
        """Open the survey link of the sent email and return the query of the redirected URL."""
        parsed = urlsplit(self._get_href_from_anchor_id(self.sent_body, 'survey'))
        response = self.url_open(f'{parsed.path}?{parsed.query}', allow_redirects=False)
        self.assertEqual(response.status_code, 301)
        return dict(parse_qsl(urlsplit(response.headers['Location']).query))

    def _get_answers(self):
        return self.env['survey.user_input'].search([('survey_id', '=', self.test_survey.id)])

    def _start_survey(self, query):
        self.url_open(f'{self.test_survey.get_start_url()}?{urlencode(query)}', allow_redirects=False)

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

    def test_mail_survey_link_signed(self):
        """Only the survey links of the sent email carry the signed trace."""
        for anchor_id, expected_trace_id, expected_token in [
            ('survey', str(self.mailing_trace.id), self.survey_token),
            ('url', None, None),
        ]:
            with self.subTest(anchor_id=anchor_id):
                href = self._get_href_from_anchor_id(self.sent_body, anchor_id)
                self.assertIn(f'/m/{self.mailing_trace.id}', href)
                query = dict(parse_qsl(urlsplit(href).query))
                self.assertEqual(query.get('mailing_trace_id'), expected_trace_id)
                self.assertEqual(query.get('mailing_trace_hash'), expected_token)

    def test_click_public(self):
        """A public click on the sent survey link passes the mailing and the
        signed trace to the survey controller, which creates the answer with the
        recipient's email and name. The email is never given in the URL."""
        query = self._click_sent_survey_link()
        self.assertEqual(query.get('utm_reference'), self.utm_reference)
        self.assertEqual(query.get('mailing_trace_id'), str(self.mailing_trace.id))
        self.assertEqual(query.get('mailing_trace_hash'), self.survey_token)
        self.assertNotIn('email', query)
        self.assertNotIn('answer_token', query)
        self.assertFalse(self._get_answers(), 'The answer is created by the survey controller')

        self._start_survey(query)
        answer = self._get_answers()
        self.assertEqual(len(answer), 1)
        self.assertEqual(answer.email, self.mailing_trace.email)
        self.assertEqual(answer.nickname, self.test_contact.name)
        self.assertEqual(answer.mass_mailing_id, self.test_mailing)
        self.assertFalse(answer.partner_id)

    def test_click_logged_user(self):
        """Logged users get the answer for their own partner, the signed trace
        is ignored."""
        self.authenticate('user_marketing', 'user_marketing')
        self._start_survey(self._click_sent_survey_link())
        answer = self._get_answers()
        self.assertEqual(len(answer), 1)
        self.assertEqual(answer.partner_id, self.user_marketing.partner_id)
        self.assertNotEqual(answer.email, self.mailing_trace.email)
        self.assertEqual(answer.mass_mailing_id, self.test_mailing)

    def test_start_invalid_mailing(self):
        """An invalid utm_reference is ignored when creating the answer."""
        for utm_reference in (
            'mailing.mailing,abc',
            f'mailing.mailing,{self.test_mailing.id + 1000}',
            f'res.partner,{self.test_mailing.id}',
        ):
            with self.subTest(utm_reference=utm_reference):
                response = self.url_open(
                    f'{self.test_survey.get_start_url()}?{urlencode({"utm_reference": utm_reference})}',
                    allow_redirects=False,
                )
                self.assertLess(response.status_code, 400)
        answers = self._get_answers()
        self.assertTrue(answers)
        self.assertFalse(answers.mass_mailing_id)

    def test_start_invalid_token(self):
        """An invalid token does not identify the recipient: the answer has no email nor nickname,
        but is still linked to the mailing."""
        other_recipient_trace = self.test_mailing.mailing_trace_ids - self.mailing_trace
        other_mailing_trace = self._create_sent_traces(self.test_mailing.copy(), self.test_contact)
        for description, trace_id, token in [
            ('No token', self.mailing_trace.id, ''),
            ('Wrong token', self.mailing_trace.id, 'wrong'),
            ('Token of another recipient', other_recipient_trace[0].id, self.survey_token),
            ('Trace of another mailing', other_mailing_trace.id, self.survey_token),
            ('Unknown trace', self.mailing_trace.id + 1000, self.survey_token),
            ('Unsubscribe token', self.mailing_trace.id, self.test_mailing._generate_mailing_recipient_token(
                self.mailing_trace.res_id, self.mailing_trace.email)),
        ]:
            with self.subTest(description):
                self.opener.cookies.clear()  # do not resume the previous answer
                previous_answers = self._get_answers()
                self._start_survey({
                    'utm_reference': self.utm_reference,
                    'mailing_trace_id': trace_id,
                    'mailing_trace_hash': token,
                })
                answer = self._get_answers() - previous_answers
                self.assertEqual(len(answer), 1)
                self.assertFalse(answer.email)
                self.assertFalse(answer.nickname)
                self.assertEqual(answer.mass_mailing_id, self.test_mailing)

    def test_retry_keeps_mailing(self):
        """Retrying a survey keeps the mailing of the previous answer."""
        self._start_survey(self._click_sent_survey_link())
        answer = self._get_answers()
        self.url_open(f'/survey/retry/{self.test_survey.access_token}/{answer.access_token}', allow_redirects=False)
        retry_answer = self._get_answers() - answer
        self.assertEqual(len(retry_answer), 1)
        self.assertEqual(retry_answer.mass_mailing_id, self.test_mailing)
