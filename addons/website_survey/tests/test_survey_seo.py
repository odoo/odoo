# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestSurveySeo(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.surveys = cls.env['survey.survey'].create([{
            'title': title,
            'access_mode': 'public',
            'users_login_required': False,
            'question_and_page_ids': [(0, 0, {
                'title': 'Question',
                'question_type': 'char_box',
            })],
        } for title in ('First Survey', 'Second Survey')])

    def assertMeta(self, url, **expected):
        """Assert the SEO metadata of the page at ``url``."""
        res = self.url_open(url)
        res.raise_for_status()
        tree = html.fromstring(res.content)
        meta = {
            'description': tree.xpath('string(//meta[@name="description"]/@content)'),
            'og_description': next(iter(tree.xpath('//meta[@property="og:description"]/@content')), None),
            'og_title': tree.xpath('string(//meta[@property="og:title"]/@content)'),
            'seo_object': tree.xpath('string(//html/@data-seo-object)'),
            'title': tree.xpath('string(//head/title)').strip(),
            'tracked': bool(tree.xpath('//html/@data-tracking-enabled')),
        }
        self.assertEqual({key: meta[key] for key in expected}, expected)

    def test_survey_layout_templates_reviewed(self):
        """Check that every survey template calling the layout is reviewed for SEO.

        A new survey template calling the layout makes this test fail: add it to
        survey_templates.xml if it displays the survey publicly, or to the excluded
        templates otherwise.
        """
        seo_templates = {
            'survey.survey_closed_expired',
            'survey.survey_page_fill',
            'survey.survey_page_print',
            'survey.survey_void_content',
        }
        excluded_templates = {
            'survey.survey_403_page',  # may not access the survey
            'survey.survey_access_error',  # may not access the survey
            'survey.survey_auth_required',  # auth is required to access the survey
            'survey.survey_page_statistics',  # results, for internal users only (No need to get SEO)
            'survey.survey_session_code',  # no survey yet
        }
        views = self.env['ir.ui.view'].search([
            ('key', '=like', 'survey.%'),
            ('type', '=', 'qweb'),
            ('inherit_id', '=', False),
            ('website_id', '=', False),
        ]).filtered(lambda view: 't-call="survey.layout"' in view.arch_db)
        self.assertEqual(
            set(views.mapped('key')), seo_templates | excluded_templates,
            "A survey template calling 'survey.layout' was added or removed: add it either to "
            "website_survey/views/survey_templates.xml if it displays the survey publicly, or "
            "to the excluded templates of this test otherwise.",
        )
        for key in seo_templates:
            view = self.env['ir.ui.view']._get_template_view(key)
            layout_call = view._get_combined_arch().find('.//t[@t-call="survey.layout"]')
            self.assertEqual(layout_call.get('seo_object'), 'survey')
            self.assertEqual(layout_call.get('additional_title'), 'survey.title')

    def test_survey_page_seo(self):
        """Check the SEO metadata of public survey pages.

        Survey pages use their survey as SEO object, with its title, description and custom SEO.
        Error pages have none, so as not to disclose the survey. No page is tracked, as their URL
        gives access to the answers.
        """
        first, second = self.surveys
        website_name = self.env.ref('base.default_website').name
        # 1. Default SEO, on each template displaying the survey
        for survey in self.surveys:
            default_meta = {
                'description': '',
                'og_description': None,
                'og_title': survey.title,
                'seo_object': repr(survey),
                'title': f'{survey.title} | {website_name}',
                'tracked': False,
            }
            answer = survey._create_answer()
            answer_url = f'/survey/{survey.access_token}/{answer.access_token}'
            # start page
            self.assertMeta(f'/survey/start/{survey.access_token}', **default_meta)
            # question page
            answer._mark_in_progress()
            self.assertMeta(answer_url, **default_meta)
            # end page
            answer._mark_done()
            self.assertMeta(answer_url, **default_meta)
            # print page
            self.assertMeta(f'/survey/print/{survey.access_token}?answer_token={answer.access_token}', **default_meta)
            # closed survey page
            survey.action_archive()
            self.assertMeta(answer_url, **default_meta)
            survey.action_unarchive()
        # 2. Description and custom SEO override the defaults, per survey
        first.write({
            'description': '<p>First Description</p>',
            'website_meta_title': 'Custom SEO Title',
            'website_meta_description': 'Custom SEO Description',
        })
        second.description = '<p>Second Description</p>'
        self.assertMeta(
            f'/survey/start/{first.access_token}',
            description='Custom SEO Description',
            og_description='Custom SEO Description',
            og_title='Custom SEO Title',
            title='Custom SEO Title',
        )
        self.assertMeta(
            f'/survey/start/{second.access_token}',
            description='Second Description',
            og_description='Second Description',
            og_title='Second Survey',
            title=f'Second Survey | {website_name}',
        )
        # 3. Error pages have no SEO object, so they do not disclose the survey, and are not tracked
        second.users_login_required = True
        for url in (
            f'/survey/{first.access_token}/wrong-token',  # access error
            f'/survey/start/{second.access_token}',  # login required
        ):
            with self.subTest(url=url):
                self.assertMeta(url, seo_object='', tracked=False)
