# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class SurveyAudienceQuestion(models.Model):
    """ A question sent by the audience of a Live Q&A survey, as opposed to
    survey.question which is authored by the survey responsible. Participants are
    identified by their survey.user_input, which gives them a token (cookie) and
    limits upvotes to one per participant. """
    _name = 'survey.audience.question'
    _description = 'Survey Audience Question'
    _order = 'vote_count desc, id'
    _rec_name = 'body'

    survey_id = fields.Many2one('survey.survey', string='Survey', required=True, index=True, ondelete='cascade')
    user_input_id = fields.Many2one(
        'survey.user_input', string='Participant', index='btree_not_null', ondelete='set null')
    author_name = fields.Char('Author')
    body = fields.Text('Question', required=True)
    answer = fields.Text('Answer')
    state = fields.Selection([
        ('pending', 'To Answer'),
        ('answered', 'Answered'),
    ], string='Status', required=True, default='pending')
    voter_ids = fields.Many2many(
        'survey.user_input', 'survey_audience_question_vote_rel', 'question_id', 'user_input_id', string='Voters')
    vote_count = fields.Integer('Votes', compute='_compute_vote_count', store=True)

    @api.depends('voter_ids')
    def _compute_vote_count(self):
        for question in self:
            question.vote_count = len(question.voter_ids)

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        questions = super().create(vals_list)
        for question in questions:
            question.survey_id._qanda_notify('survey_qanda_question_update', question._qanda_public_values())
        return questions

    def write(self, vals):
        res = super().write(vals)
        if vals.keys() & {'author_name', 'body', 'answer', 'state'}:
            for question in self:
                question.survey_id._qanda_notify('survey_qanda_question_update', question._qanda_public_values())
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_qanda_retract(self):
        for question in self:
            question.survey_id._qanda_notify('survey_qanda_question_update', {'id': question.id, 'state': 'retracted'})
        self.survey_id.filtered(lambda s: s.qanda_displayed_question_id in self).action_qanda_hide_question()

    # ------------------------------------------------------------
    # ACTIONS
    # ------------------------------------------------------------

    def action_answer(self, answer):
        if not (answer := (answer or '').strip()):
            raise UserError(self.env._('The answer cannot be empty.'))
        self.write({'answer': answer, 'state': 'answered'})

    def action_show_on_screen(self):
        self.ensure_one()
        self.survey_id.qanda_displayed_question_id = self
        self.survey_id._qanda_notify('survey_qanda_display', self._qanda_public_values())

    # ------------------------------------------------------------
    # AUDIENCE
    # ------------------------------------------------------------

    def _qanda_vote(self, user_input, vote):
        """ Set the vote of a participant (vote=True) or withdraw it (vote=False).
        Returns whether they vote for the question afterwards. """
        self.ensure_one()
        if self.user_input_id == user_input:
            return False
        self.voter_ids = [Command.link(user_input.id) if vote else Command.unlink(user_input.id)]
        self.survey_id._qanda_notify('survey_qanda_vote', {'id': self.id, 'vote_count': self.vote_count})
        return vote

    # ------------------------------------------------------------
    # TOOLS
    # ------------------------------------------------------------

    def _qanda_public_values(self):
        """ What the audience sees: never the participant record. """
        self.ensure_one()
        return {
            'id': self.id,
            'body': self.body,
            'author_name': self.author_name or '',
            'answer': self.answer or '',
            'state': self.state,
            'vote_count': self.vote_count,
        }
