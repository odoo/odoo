# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, models, fields
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tools import html2plaintext, email_normalize
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.phone_validation.tools import phone_validation

from collections import defaultdict
from markupsafe import Markup


class ChatbotScriptStep(models.Model):
    _name = 'chatbot.script.step'
    _description = 'Chatbot Script Step'
    _order = 'sequence, id'

    name = fields.Char(string="Name", compute="_compute_name")
    message = fields.Html(string="Message", translate=True)
    sequence = fields.Integer(string='Sequence')
    chatbot_script_id = fields.Many2one(
        'chatbot.script', string='Chatbot', required=True, index=True, ondelete='cascade')
    step_type = fields.Selection([
        ('text', 'Text'),
        ('question_selection', 'Question'),
        ('question_email', 'Email'),
        ('question_phone', 'Phone'),
        ('forward_operator', 'Forward to Operator'),
        ('free_input_single', 'Free Input'),
        ('free_input_multi', 'Free Input (Multi-Line)'),
    ], default='text', required=True)
    # answers
    answer_ids = fields.One2many(
        'chatbot.script.answer', 'script_step_id',
        copy=True, string='Answers')
    triggering_answer_ids = fields.Many2many(
        'chatbot.script.answer', ui_domain="[('script_step_id.sequence', '<', sequence), ('script_step_id.chatbot_script_id', '=', chatbot_script_id)]",
        compute='_compute_triggering_answer_ids', readonly=False, store=True,
        copy=False,  # copied manually, see chatbot.script#copy
        string='Only If', help='Show this step only if all of these answers have been selected.')
    # forward-operator specifics
    is_forward_operator_child = fields.Boolean(compute='_compute_is_forward_operator_child')
    operator_expertise_ids = fields.Many2many(
        "im_livechat.expertise",
        string="Operator Expertise",
        help="When forwarding live chat conversations, the chatbot will prioritize users with matching expertise.",
    )

    @api.depends("sequence", "chatbot_script_id")
    @api.depends_context('lang')
    def _compute_name(self):
        for step in self:
            step.name = self.env._(
                "%(title)s - Step %(sequence)d",
                title=step.chatbot_script_id.title,
                sequence=step.sequence,
            )

    @api.depends('sequence')
    def _compute_triggering_answer_ids(self):
        for step in self.filtered('triggering_answer_ids'):
            update_command = [Command.unlink(answer.id) for answer in step.triggering_answer_ids
                                if answer.script_step_id.sequence >= step.sequence]
            if update_command:
                step.triggering_answer_ids = update_command

    @api.depends(
        "chatbot_script_id.script_step_ids.answer_ids",
        "chatbot_script_id.script_step_ids.sequence",
        "chatbot_script_id.script_step_ids.step_type",
        "chatbot_script_id.script_step_ids.triggering_answer_ids",
        "sequence",
        "triggering_answer_ids",
    )
    def _compute_is_forward_operator_child(self):
        parent_steps_by_chatbot = {}
        for chatbot in self.chatbot_script_id:
            parent_steps_by_chatbot[chatbot.id] = chatbot.script_step_ids.filtered(
                lambda step: step.step_type in ["forward_operator", "question_selection"]
            ).sorted(lambda s: s.sequence, reverse=True)
        for step in self:
            parent_steps = parent_steps_by_chatbot[step.chatbot_script_id.id].filtered(
                lambda s: s.sequence < step.sequence
            )
            parent = step
            while True:
                parent = parent._get_parent_step(parent_steps)
                if not parent or parent.step_type == "forward_operator":
                    break
            step.is_forward_operator_child = parent and parent.step_type == "forward_operator"

    @api.model_create_multi
    def create(self, vals_list):
        """ Ensure we correctly assign sequences when creating steps.
        Indeed, sequences are very important within the script, and will break the whole flow if
        not correctly defined.

        This override will group created steps by chatbot_id and increment the sequence accordingly.
        It will also look for an existing step for that chatbot and resume from the highest sequence.

        This cannot be done in a default_value for the sequence field as we cannot search by
        runbot_id.
        It is also safer and more efficient to do it here (we can batch everything).

        It is still possible to manually pass the 'sequence' in the values, which will take priority. """

        vals_by_chatbot_id = {}
        for vals in vals_list:
            chatbot_id = vals.get('chatbot_script_id')
            if chatbot_id:
                step_values = vals_by_chatbot_id.get(chatbot_id, [])
                step_values.append(vals)
                vals_by_chatbot_id[chatbot_id] = step_values

        read_group_results = self.env['chatbot.script.step']._read_group(
            [('chatbot_script_id', 'in', list(vals_by_chatbot_id))],
            ['chatbot_script_id'],
            ['sequence:max'],
        )
        max_sequence_by_chatbot = {
            chatbot_script.id: sequence
            for chatbot_script, sequence in read_group_results
        }

        for chatbot_id, step_vals in vals_by_chatbot_id.items():
            current_sequence = 0
            if chatbot_id in max_sequence_by_chatbot:
                current_sequence = max_sequence_by_chatbot[chatbot_id] + 1

            for vals in step_vals:
                if 'sequence' in vals:
                    current_sequence = vals.get('sequence')
                else:
                    vals['sequence'] = current_sequence
                    current_sequence += 1

        return super().create(vals_list)

    # --------------------------
    # Business Methods
    # --------------------------

    def _chatbot_prepare_customer_values(self, discuss_channel, create_partner=True, update_partner=True):
        """Retrieve default customer values from a ``discuss.channel``
        following a ``chatbot.script``.

        This method will return a dict containing the 'customer' values:

        * ``partner``: the created partner (see ``create_partner``) or the
          partner from the environment if not public.
        * ``email``: the email extracted from the ``discuss.channel`` messages
          (see step type ``question_email``).
        * ``phone``: the phone extracted from the ``discuss.channel`` messages
          (see step type ``question_phone``).
        * ``description``: a default description containing "Please contact me
          on" and "Please call me on" with the related email and phone. Can be
          used as a default description when creating leads or tickets, for
          example.
        * ``lang``: the ``res.lang`` of the visitor, if known.
        * ``country``: the ``res.country`` of the visitor, if known.

        :param discuss_channel: The ``discuss.channel`` holding the visitor's
            conversation with the bot.
        :type discuss_channel: discuss.channel
        :param bool create_partner: Whether to create a ``res.partner`` if the
            current user is public. Defaults to ``True``.
        :param bool update_partner: Whether to update the email, phone, lang
            and country on the ``res.partner`` from the environment (if not a
            public user) when those are not set yet. Defaults to ``True``.
        :returns: A dict containing the customer values
            (``partner``, ``email``, ``phone``, ``description``, ``lang``,
            ``country``).
        :rtype: dict
        """

        partner = False
        user_inputs = discuss_channel._chatbot_find_customer_values_in_messages({
            'question_email': 'email',
            'question_phone': 'phone',
        })
        input_email = user_inputs.get('email', False)
        input_phone = user_inputs.get('phone', False)
        country = discuss_channel._get_customer_country()
        lang = discuss_channel.livechat_lang_id

        if self.env.user._is_public() and create_partner:
            partner_values = {
                'name': input_email,
                'email': input_email,
                'phone': input_phone,
                'country_id': country.id,
            }
            if lang.active:
                partner_values['lang'] = lang.code
            partner = self.env['res.partner'].create(partner_values)
        elif not self.env.user._is_public():
            partner = self.env.user.partner_id
            if update_partner:
                update_values = {}
                if input_email and not partner.email:
                    update_values['email'] = input_email
                if input_phone and not partner.phone:
                    update_values['phone'] = input_phone
                if lang.active and not partner.lang:
                    update_values['lang'] = lang.code
                if country and not partner.country_id:
                    update_values['country_id'] = country.id
                if update_values:
                    partner.write(update_values)

        description = Markup('')
        if input_email:
            description += Markup("%s<strong>%s</strong><br>") % (_("Email: "), input_email)
        if input_phone:
            description += Markup("%s<strong>%s</strong><br>") % (_("Phone: "), input_phone)
        if description:
            description += Markup('<br>')

        return {
            'partner': partner,
            'email': input_email,
            'phone': input_phone,
            'description': description,
            'lang': lang,
            'country': country,
        }

    def _find_first_user_free_input(self, discuss_channel):
        """Find the first message from the visitor responding to a free_input step."""
        chatbot_partner = self.chatbot_script_id.operator_partner_id
        for answer in discuss_channel.sudo().chatbot_message_ids.sorted("id"):
            if answer.script_step_id.step_type not in ("free_input_single", "free_input_multi"):
                continue
            message = answer.mail_message_id.with_env(self.env)
            if message.has_access('read') and message.author_id != chatbot_partner:
                return message.with_prefetch()
        return self.env["mail.message"]

    def _fetch_next_step(self, selected_answer_ids):
        """ Fetch the next step depending on the user's selected answers.
            If a step contains multiple triggering answers from the same step the condition between
            them must be a 'OR'. If is contains multiple triggering answers from different steps the
            condition between them must be a 'AND'.

            e.g:

            STEP 1 : A B
            STEP 2 : C D
            STEP 3 : E
            STEP 4 ONLY IF A B C E

            Scenario 1 (A C E):

            A in (A B) -> OK
            C in (C)   -> OK
            E in (E)   -> OK

            -> OK

            Scenario 2 (B D E):

            B in (A B) -> OK
            D in (C)   -> NOK
            E in (E)   -> OK

            -> NOK
        """
        self.ensure_one()
        domain = Domain('chatbot_script_id', '=', self.chatbot_script_id.id) & Domain('sequence', '>', self.sequence)
        if selected_answer_ids:
            domain &= Domain('triggering_answer_ids', 'in', selected_answer_ids.ids + [False])
        if non_welcome_step_types := self.chatbot_script_id._get_non_welcome_step_types():
            domain &= (
                Domain('step_type', 'not in', non_welcome_step_types)
                | Domain('sequence', '>', self.chatbot_script_id._get_welcome_steps()[-1:].sequence)
            )
        steps = self.env['chatbot.script.step'].search(domain)
        for step in steps:
            if not step.triggering_answer_ids:
                return step
            answers_by_step = defaultdict(list)
            for answer in step.triggering_answer_ids:
                answers_by_step[answer.script_step_id.id].append(answer)
            if all(any(answer in step_triggering_answers for answer in selected_answer_ids)
                   for step_triggering_answers in answers_by_step.values()):
                return step
        return self.env['chatbot.script.step']

    def _is_preceded_by_email_step(self, selected_answer_ids):
        """ Return True if the selected answers trigger a 'question_email' step before this step. """
        self.ensure_one()
        email_steps = self.chatbot_script_id.script_step_ids.filtered(
            lambda step: step.step_type == "question_email" and step.sequence < self.sequence
        )
        for email_step in email_steps:
            answers_by_question = email_step.triggering_answer_ids.grouped("script_step_id")
            if all(answers & selected_answer_ids for answers in answers_by_question.values()):
                return True
        return False

    def _is_reachable_without_email(self):
        """ Return True if at least one combination of answers leads to this step without going
        through a 'question_email' step. """
        self.ensure_one()
        # later steps can never lead back to this step
        steps = self.chatbot_script_id.script_step_ids.filtered(lambda step: step.sequence < self.sequence).sorted("sequence") + self
        # other steps never change which question, email or this step comes next
        branching_steps = steps.filtered(lambda step: step.step_type in ("question_selection", "question_email") or step == self)
        # (step, answers) couples already walked through without reaching this step
        checked = set()

        def next_step(step, answers):
            """ Like `_fetch_next_step`, on the steps in memory so that unsaved changes are used. """
            for later_step in steps:
                if later_step.sequence > step.sequence and all(
                    question_answers & answers
                    for question_answers in later_step.triggering_answer_ids.grouped("script_step_id").values()
                ):
                    return later_step
            return self.env["chatbot.script.step"]

        def walk(step, selected_answers):
            while step:
                if step == self:
                    return True
                if step.step_type == "question_email":
                    return False
                if step.step_type == "question_selection":
                    for answer in step.answer_ids:
                        answers = selected_answers | answer
                        following_step = next_step(step, answers)
                        # only keep the answers that can still change the next question, email or
                        # this step, so that visitors who only differ by other answers are walked
                        # through once
                        later_steps = branching_steps.filtered(lambda later_step: later_step.sequence > following_step.sequence)
                        answers &= later_steps.triggering_answer_ids
                        if (following_step, answers) in checked:
                            continue
                        checked.add((following_step, answers))
                        if walk(following_step, answers):
                            return True
                    return False
                step = next_step(step, selected_answers)
            return False

        return walk(steps[:1], self.env["chatbot.script.answer"])

    def _get_parent_step(self, all_parent_steps):
        """ Returns the first preceding step that matches either the triggering answers
         or the possible answers the user can select """
        self.ensure_one()

        if not self.chatbot_script_id.ids:
            return self.env['chatbot.script.step']

        for step in all_parent_steps:
            if step.sequence >= self.sequence:
                continue
            if self.triggering_answer_ids:
                if not (all(answer in self.triggering_answer_ids for answer in step.triggering_answer_ids) or
                        any(answer in self.triggering_answer_ids for answer in step.answer_ids)):
                    continue
            elif step.triggering_answer_ids:
                continue
            return step
        return self.env['chatbot.script.step']

    def _is_last_step(self, discuss_channel=False):
        self.ensure_one()
        discuss_channel = discuss_channel or self.env['discuss.channel']

        # if it's not a question and if there is no next step, then we end the script
        # sudo: chatbot.script.answser - visitor can access their own answers
        if self.step_type != "question_selection" and not self._fetch_next_step(
            discuss_channel.sudo().chatbot_message_ids.user_script_answer_id
        ):
            return True

        return False

    def _process_answer(self, discuss_channel, message_body):
        """ Method called when the user reacts to the current chatbot.script step.
        For most chatbot.script.step#step_types it simply returns the next chatbot.script.step of
        the script (see '_fetch_next_step').

        Some extra processing is done for steps of type 'question_email' and 'question_phone' where
        we store the user raw answer (the mail message HTML body) into the chatbot.message in order
        to be able to recover it later (see '_chatbot_prepare_customer_values').

        :param discuss_channel:
        :param message_body:
        :return: script step to display next
        :rtype: 'chatbot.script.step' """

        self.ensure_one()

        user_text_answer = html2plaintext(message_body)
        if self.step_type == 'question_email' and not email_normalize(user_text_answer):
            # if this error is raised, display an error message but do not go to next step
            raise ValidationError(_('"%s" is not a valid email.', user_text_answer))
        if self.step_type == "question_phone":
            try:
                phone_validation.phone_parse(user_text_answer, discuss_channel.country_id.code)
            except UserError:
                raise ValidationError(self.env._("'%s' is not a valid phone number.", user_text_answer))

        if self.step_type in ["question_email", "question_phone"]:
            chatbot_message = self.env['chatbot.message'].search([
                ('discuss_channel_id', '=', discuss_channel.id),
                ('script_step_id', '=', self.id),
            ], limit=1)

            if chatbot_message:
                chatbot_message.write({'user_raw_answer': message_body})
                self.env.flush_all()

        # sudo: chatbot.script.answer - visitor can access their own answer
        return self._fetch_next_step(discuss_channel.sudo().chatbot_message_ids.user_script_answer_id)

    def _process_step(self, discuss_channel):
        """ When we reach a chatbot.step in the script we need to do some processing on behalf of
        the bot. Which is for most chatbot.script.step#step_types just posting the message field.

        Some extra processing may be required for special step types such as 'forward_operator',
        'create_lead', 'create_ticket' (in their related bridge modules).
        Those will have a dedicated processing method with specific docstrings.

        Returns the mail.message posted by the chatbot's operator_partner_id. """
        self.ensure_one()
        if self.step_type == 'forward_operator':
            return discuss_channel._forward_human_operator(chatbot_script_step=self)
        return {
            "message": discuss_channel._chatbot_post_message(self.chatbot_script_id, self.message)
        }

    def _store_script_step_fields(self, res: Store.FieldList):
        res.many("answer_ids", "_store_script_answer_fields")
        res.attr("is_last", lambda step: step._is_last_step(), version=False)
        res.extend(["message", "step_type"])
