# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.survey.tests import common
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestSurveyQanda(common.TestSurveyCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.qanda = cls.env['survey.survey'].with_user(cls.survey_manager).create({
            'title': 'Ask Me Anything',
            'survey_type': 'qanda',
            'access_mode': 'public',
        })
        cls.other_qanda = cls.env['survey.survey'].with_user(cls.survey_manager).create({
            'title': 'Another Q&A',
            'survey_type': 'qanda',
            'access_mode': 'public',
        })

    def setUp(self):
        super().setUp()
        self.bus_messages = []

        def _sendone(bus, channel, notification_type, message):
            self.bus_messages.append((channel, notification_type, message))

        self.patch(type(self.env['bus.bus']), '_sendone', _sendone)

    # ------------------------------------------------------------
    # TOOLS
    # ------------------------------------------------------------

    def _new_participant(self, survey=None):
        return (survey or self.qanda).sudo()._create_answer(user=self.env.ref('base.public_user'))

    def _public_messages(self):
        return [(notif_type, msg) for channel, notif_type, msg in self.bus_messages if channel == self.qanda.access_token]

    def _submit(self, answer, bodies, **kwargs):
        return self.make_jsonrpc_request(
            f'/survey/qanda/submit/{self.qanda.access_token}/{answer.access_token}', {'bodies': bodies, **kwargs})

    def _vote(self, answer, question, vote=True):
        return self.make_jsonrpc_request(
            f'/survey/qanda/vote/{self.qanda.access_token}/{answer.access_token}',
            {'question_id': question.id, 'vote': vote})

    def _open(self):
        self.qanda.with_user(self.survey_user).action_qanda_open()

    def _create_question(self, participant, state='pending', **values):
        return self.env['survey.audience.question'].create({
            'survey_id': self.qanda.id,
            'user_input_id': participant.id,
            'body': 'What is the airspeed velocity of an unladen swallow?',
            'state': state,
            **values,
        })

    # ------------------------------------------------------------
    # TESTS
    # ------------------------------------------------------------

    def test_qanda_submit_closed(self):
        participant = self._new_participant()
        self.assertEqual(self._submit(participant, ['Too late?']), {'error': 'session_closed'})
        self.assertFalse(self.qanda.audience_question_ids)

        self._open()
        self.qanda.with_user(self.survey_user).action_qanda_close()
        self.assertEqual(self._submit(self._new_participant(), ['Still too late?']), {'error': 'session_closed'})
        self.assertFalse(self.qanda.audience_question_ids)

    def test_qanda_submit(self):
        self._open()
        author, other = self._new_participant(), self._new_participant()

        result = self._submit(author, ['  Why is the sky blue?  ', '', 'x' * 2000, 42], author_name='Brian')
        self.assertEqual(len(result['questions']), 2)
        questions = self.qanda.audience_question_ids.sorted('id')
        self.assertEqual(questions.mapped('body'), ['Why is the sky blue?', 'x' * 1000])
        self.assertEqual(set(questions.mapped('state')), {'pending'})
        self.assertEqual(questions.user_input_id, author)
        self.assertEqual(set(questions.mapped('author_name')), {'Brian'})
        self.assertEqual(self.qanda.audience_question_pending_count, 2)

        messages = self._public_messages()
        self.assertEqual([notif_type for notif_type, _msg in messages], ['survey_qanda_question_update'] * 2)
        self.assertNotIn('user_input_id', messages[0][1], 'The participant record is never broadcast')

        self.assertEqual(self._submit(author, ['   ']), {'error': 'question_empty'})

        other_page = self.url_open(f'/survey/{self.qanda.access_token}/{other.access_token}')
        other_page.raise_for_status()
        self.assertIn('o_survey_qanda_form', other_page.text)
        self.assertIn('Why is the sky blue?', other_page.text, 'Questions are public at once')

    def test_qanda_answer_and_screen(self):
        self._open()
        question = self._create_question(self._new_participant()).with_user(self.survey_user)

        with self.assertRaises(UserError):
            question.action_answer('   ')
        question.action_answer('African or European?')
        self.assertEqual(question.state, 'answered')
        self.assertEqual(self.qanda.audience_question_pending_count, 0)
        self.assertEqual(self._public_messages()[-1][1]['answer'], 'African or European?')

        question.action_show_on_screen()
        self.assertEqual(self.qanda.qanda_displayed_question_id, question)
        self.assertEqual(self._public_messages()[-1], ('survey_qanda_display', question._qanda_public_values()))
        question.action_show_on_screen()
        self.assertEqual(self.qanda.qanda_displayed_question_id, question, 'Showing twice keeps it shown')
        self.qanda.with_user(self.survey_user).action_qanda_hide_question()
        self.assertFalse(self.qanda.qanda_displayed_question_id)
        self.assertEqual(self._public_messages()[-1], ('survey_qanda_display', {}))

    def test_qanda_edit_and_delete_notify(self):
        self._open()
        question = self._create_question(self._new_participant())
        question.action_show_on_screen()
        self.bus_messages.clear()

        question.body = 'What is your favourite colour?'
        self.assertEqual(self._public_messages()[-1][1]['body'], 'What is your favourite colour?')

        question.unlink()
        self.assertIn(('survey_qanda_question_update', {'id': question.id, 'state': 'retracted'}), self._public_messages())
        self.assertFalse(self.qanda.qanda_displayed_question_id, 'A deleted question leaves the screen')
        self.assertEqual(self._public_messages()[-1], ('survey_qanda_display', {}))

    def test_qanda_vote(self):
        self._open()
        author, voter = self._new_participant(), self._new_participant()
        question = self._create_question(author)

        self.assertEqual(self._vote(voter, question), {'voted': True, 'vote_count': 1})
        self.assertEqual(question.voter_ids, voter)
        self.assertEqual(self._public_messages()[-1], ('survey_qanda_vote', {'id': question.id, 'vote_count': 1}))
        self.assertEqual(self._vote(voter, question), {'voted': True, 'vote_count': 1}, 'Voting twice counts once')
        self.assertEqual(self._vote(voter, question, vote=False), {'voted': False, 'vote_count': 0})

        self.assertEqual(self._vote(author, question), {'voted': False, 'vote_count': 0}, 'No vote on your own question')

        foreign_question = self.env['survey.audience.question'].create({
            'survey_id': self.other_qanda.id,
            'body': 'Wrong room?',
        })
        self.assertEqual(self._vote(voter, foreign_question), {'error': 'question_wrong'})

    def test_qanda_access(self):
        question = self._create_question(self._new_participant())

        self.env.invalidate_all()
        self.assertEqual(self.env['survey.audience.question'].with_user(self.survey_user).search([]), question)
        self.qanda.restrict_user_ids = self.survey_manager
        self.env.invalidate_all()
        self.assertFalse(self.env['survey.audience.question'].with_user(self.survey_user).search([]))
        self.assertEqual(self.env['survey.audience.question'].with_user(self.survey_manager).search([]), question)

        for user in (self.user_emp, self.user_portal, self.env.ref('base.public_user')):
            with self.assertRaises(AccessError):
                question.with_user(user).read(['body'])

    def test_qanda_launch_from_session_code(self):
        """ The "Launch Session" button of the /s/<code> page opens a Q&A, not a quiz session. """
        action = self.qanda.with_user(self.survey_user).action_start_session()
        self.assertEqual(self.qanda.session_state, 'in_progress')
        self.assertEqual(action['url'], f'/survey/qanda/present/{self.qanda.access_token}')

    def test_qanda_session_code(self):
        response = self.url_open(f'/s/{self.qanda.session_code}')
        self.assertIn('o_survey_quick_access', response.text, 'A closed Q&A shows the code page')
        self.assertNotIn('o_survey_qanda_form', response.text)

        self._open()
        response = self.url_open(f'/s/{self.qanda.session_code}')
        response.raise_for_status()
        self.assertIn('o_survey_qanda_form', response.text)
        self.assertIn('Ask Me Anything', response.text)

    def test_qanda_tour_participant(self):
        self._open()
        self.start_tour(f'/s/{self.qanda.session_code}', 'test_survey_qanda_participant')
        self.assertEqual(self.qanda.audience_question_ids.body, 'Is this the real life?')

    def test_qanda_tour_board(self):
        self._open()
        question = self._create_question(self._new_participant(), body='Is this the real life?')
        self.start_tour(
            f'/odoo/action-survey.action_survey_form/{self.qanda.id}', 'test_survey_qanda_board', login='admin')
        self.assertEqual(question.state, 'answered')
        self.assertEqual(question.answer, 'Is this just fantasy?')

    def test_qanda_tour_presenter(self):
        self._open()
        participant = self._new_participant()
        spotlight = self._create_question(participant, body='Is this the real life?')
        spotlight.action_answer('Is this just fantasy?')
        spotlight.action_show_on_screen()
        self._create_question(participant, body='No escape from reality?')
        top = self._create_question(participant, body='Caught in a landslide?')
        top._qanda_vote(self._new_participant(), True)
        self.start_tour(f'/survey/qanda/present/{self.qanda.access_token}', 'test_survey_qanda_presenter', login='admin')
