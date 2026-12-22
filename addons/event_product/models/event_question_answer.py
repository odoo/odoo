# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EventQuestionAnswer(models.Model):
    _inherit = 'event.question.answer'

    product_id = fields.Many2one(
        'product.product', string='Product', index='btree_not_null',
        domain=[('sale_ok', '=', True), ('service_tracking', '!=', 'event'), ('type', '!=', 'combo')])
    max_quantity = fields.Integer(
        string='Maximum',
        help="Define the maximum number of times this product can be selected through this answer. "
             "Set 0 to ignore this rule set as unlimited.")

    _check_max_quantity_positive = models.Constraint(
        'CHECK(max_quantity >= 0)',
        "The maximum quantity of an answer cannot be negative.",
    )

    @api.constrains('product_id')
    def _check_product_id(self):
        """ The product of an answer is sold on its own, under the ticket of the attendee: it can
        neither be a registration product, which needs its own ticket, nor a combo, which needs its
        choices. """
        for answer in self:
            if answer.product_id.service_tracking == 'event' or answer.product_id.type == 'combo':
                raise ValidationError(_(
                    "The product of the answer %(answer)s cannot be an event registration or a combo.",
                    answer=answer.name,
                ))

    @api.constrains('product_id', 'max_quantity')
    def _check_max_quantity_selected(self):
        """ The maximum cannot be lower than the number of times the answer is already selected by
        confirmed attendees, or these attendees could not be updated anymore (e.g. checked in). """
        limited_answers = self.filtered(lambda answer: answer.product_id and answer.max_quantity)
        if not limited_answers:
            return
        selection_counts = self.env['event.registration.answer'].sudo()._read_group(
            domain=[
                ('value_answer_id', 'in', limited_answers.ids),
                ('registration_id.state', 'in', ['open', 'done']),
                ('registration_id.active', '=', True),
            ],
            groupby=['registration_id.event_id', 'value_answer_id'],
            aggregates=['__count'],
        )
        for event, answer, count in selection_counts:
            if count > answer.max_quantity:
                raise ValidationError(_(
                    "The maximum of the answer %(answer)s cannot be lower than the %(count)s times it is "
                    "already selected for %(event)s.",
                    answer=answer.name, count=count, event=event.name,
                ))

    def _get_quantities_available(self, event):
        """ Return how many more times each answer of self can be selected on the given event,
        counting the confirmed registrations like for seats. Answers without product or maximum
        are unlimited and left out. A negative quantity means the maximum is already exceeded.

        :return: {event.question.answer: quantity}
        """
        limited_answers = self.filtered(lambda answer: answer.product_id and answer.max_quantity)
        if not limited_answers:
            return {}
        selection_count_per_answer = dict(self.env['event.registration.answer'].sudo()._read_group(
            domain=[
                ('value_answer_id', 'in', limited_answers.ids),
                ('registration_id.event_id', '=', event.id),
                ('registration_id.state', 'in', ['open', 'done']),
                ('registration_id.active', '=', True),
            ],
            groupby=['value_answer_id'],
            aggregates=['__count'],
        ))
        return {
            answer: answer.max_quantity - selection_count_per_answer.get(answer, 0)
            for answer in limited_answers
        }

    def _verify_quantities_availability(self, event, count_per_answer=None):
        """ Check the answers of self can still be selected on the given event.

        :param event: `event.event` record
        :param dict count_per_answer: {event.question.answer: count}, the number of new selections
          of each answer. Without count, only check the maximum is not already exceeded.
        :raises ValidationError: if an answer is selected more times than its maximum
        """
        count_per_answer = count_per_answer or {}
        sold_out_info = [
            _("%(question)s: %(answer)s (%(quantity)s left)",
              question=answer.question_id.title, answer=answer.name, quantity=max(quantity, 0))
            for answer, quantity in self._get_quantities_available(event).items()
            if quantity < count_per_answer.get(answer, 0)
        ]
        if sold_out_info:
            raise ValidationError(_(
                "These options cannot be selected that many times for %(event_name)s:\n%(sold_out_info)s",
                event_name=event.name,
                sold_out_info="\n".join(sold_out_info),
            ))
