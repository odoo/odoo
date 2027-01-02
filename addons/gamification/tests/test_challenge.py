# Part of Odoo. See LICENSE file for full copyright and licensing details.

import datetime
from freezegun import freeze_time
from datetime import timedelta

from odoo.addons.gamification.tests.common import TransactionCaseGamification
from odoo.addons.mail.tests.common import mail_new_test_user, MailCase
from odoo.exceptions import UserError
from odoo.tools import mute_logger


class TestGamificationCommon(TransactionCaseGamification):

    def setUp(self):
        super(TestGamificationCommon, self).setUp()
        employees_group = self.env.ref('base.group_user')
        self.user_ids = employees_group.all_user_ids

        # Push demo user into the challenge before creating a new one
        self.env.ref('gamification.challenge_base_discover')._update_all()
        self.robot = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'R2D2',
            'login': 'r2d2@openerp.com',
            'email': 'r2d2@openerp.com',
            'group_ids': [(6, 0, [employees_group.id])]
        })
        self.badge_good_job = self.env.ref('gamification.badge_good_job')


class test_challenge(TestGamificationCommon):

    def test_00_join_challenge(self):
        challenge = self.env.ref('gamification.challenge_base_discover')
        self.assertGreaterEqual(len(challenge.user_ids), len(self.user_ids), "Not enough users in base challenge")
        challenge._update_all()
        self.assertGreaterEqual(len(challenge.user_ids), len(self.user_ids)+1, "These are not droids you are looking for")

    def test_10_reach_challenge(self):
        Goals = self.env['gamification.goal']
        challenge = self.env.ref('gamification.challenge_base_discover')

        challenge.state = 'inprogress'
        self.assertEqual(challenge.state, 'inprogress', "Challenge failed the change of state")

        goal_ids = Goals.search([('challenge_id', '=', challenge.id), ('state', '!=', 'draft')])
        self.assertEqual(len(goal_ids), len(challenge.line_ids) * len(challenge.user_ids.ids), "Incorrect number of goals generated, should be 1 goal per user, per challenge line")

        demo = self.user_demo
        # demo user will set a timezone
        demo.tz = "Europe/Brussels"
        goal_ids = Goals.search([('user_id', '=', demo.id), ('definition_id', '=', self.env.ref('gamification.definition_base_timezone').id)])

        goal_ids.update_goal()

        missed = goal_ids.filtered(lambda g: g.state != 'reached')
        self.assertFalse(missed, "Not every goal was reached after changing timezone")

        # reward for two firsts as admin may have timezone
        badge_id = self.badge_good_job.id
        challenge.write({'reward_first_id': badge_id, 'reward_second_id': badge_id})
        challenge.state = 'done'

        badge_ids = self.env['gamification.badge.user'].search([('badge_id', '=', badge_id), ('user_id', '=', demo.id)])
        self.assertEqual(len(badge_ids), 1, "Demo user has not received the badge")

    @mute_logger('odoo.models.unlink', 'odoo.addons.mail', 'odoo.addons.auth_signup')
    def test_20_update_all_goals_filter(self):
        # Enroll two internal and two portal users in the challenge
        (
            portal_last_active_old,
            portal_last_active_recent,
            internal_last_active_old,
            internal_last_active_recent,
        ) = all_test_users = self.env['res.users'].create([
            {
                'name': f'{kind} {age} login',
                'login': f'{kind}_{age}',
                'email': f'{kind}_{age}',
                'group_ids': [(6, 0, group_ids)],
            }
            for kind, group_ids in (
                ('Portal', []),
                ('Internal', [self.env.ref('base.group_user').id]),
            )
            for age in ('Old', 'Recent')
        ])

        challenge = self.env.ref('gamification.challenge_base_discover')
        challenge.write({
            'state': 'inprogress',
            'user_domain': False,
            'user_ids': [(6, 0, all_test_users.ids)]
        })

        # Setup user presence
        challenge.user_ids.presence_ids.unlink()

        # Create "old" log in records
        for user in (
            portal_last_active_old,
            portal_last_active_recent,
            internal_last_active_old,
            internal_last_active_recent,
        ):
            self.env["mail.presence"]._update_presence(user, 20 * 60 * 1000)  # 20 min

        # Reset goal objective values
        all_test_users.partner_id.tz = False

        # Regenerate all goals
        self.env['gamification.goal'].search([]).unlink()
        self.assertFalse(self.env['gamification.goal'].search([]))

        challenge.action_check()
        goal_ids = self.env['gamification.goal'].search(
            [('challenge_id', '=', challenge.id), ('state', '!=', 'draft'), ('user_id', 'in', challenge.user_ids.ids)]
        )
        self.assertEqual(len(goal_ids), 4)
        self.assertEqual(set(goal_ids.mapped('state')), {'inprogress'})

        # +1 second to avoid microsecond inaccuracy when comparing to write_date in _update_all
        current_date = datetime.datetime.now() + timedelta(seconds=1)
        with freeze_time(current_date):
            # Update presence for 2 users
            self.env["mail.presence"]._update_presence(internal_last_active_recent)
            self.env["mail.presence"]._update_presence(portal_last_active_recent)

        # Update goal objective checked by goal definition
        all_test_users.partner_id.write({'tz': 'Europe/Paris'})
        all_test_users.flush_recordset()

        # Update goals as done by _cron_update
        challenge._update_all()
        unchanged_goal_ids = self.env['gamification.goal'].search([
            ('challenge_id', '=', challenge.id),
            ('state', '=', 'inprogress'),  # others were updated to "reached"
            ('user_id', 'in', challenge.user_ids.ids),
        ])
        # Check that goals of users not recently active were not updated
        self.assertEqual(
            portal_last_active_old | internal_last_active_old,
            unchanged_goal_ids.user_id,
        )

    def test_30_create_challenge_with_sum_goal(self):
        challenge = self.env['gamification.challenge'].create({
            'name': 'test',
            'state': 'draft',
            'user_domain': '[("active", "=", True)]', #Include all active users to get a least one participant
            'reward_id': 1,
        })

        model = self.env['ir.model'].search([('model', '=', 'gamification.badge')])[0]
        field = self.env['ir.model.fields'].search([('model', '=', 'gamification.badge'), ('name', '=', 'rule_max_number')])[0]

        sum_goal = self.env['gamification.goal.definition'].create({
            'name': 'test',
            'computation_mode': 'sum',
            'model_id': model.id,
            'field_id': field.id
        })

        self.env['gamification.challenge.line'].create({
            'challenge_id': challenge.id,
            'definition_id': sum_goal.id,
            'condition': 'higher',
            'target_goal': 1
        })

        challenge.action_start()

        self.assertEqual(
            challenge.state,
            'inprogress',
            "Challenge failed to start",
        )

    def test_40_create_challenge_with_sum_goal(self):
        challenge = self.env['gamification.challenge'].create({
            'name': 'Test Challenge',
            'state': 'draft',
            'user_domain': '[("active", "=", True)]',
            'reward_id': 1,
        })

        model = self.env['ir.model'].search([('model', '=', 'gamification.badge')], limit=1)

        field = self.env['ir.model.fields'].search([
            ('model', '=', 'gamification.badge'),
            ('name', '=', 'name')
        ], limit=1)

        self.assertNotIn(field.ttype, {'integer', 'float', 'monetary'}, "Field should not be numeric")

        sum_goal = self.env['gamification.goal.definition'].create({
            'name': 'Test Definition',
            'computation_mode': 'sum',
            'model_id': model.id,
            'field_id': field.id,
        })

        existing_badges_count = len(self.env['gamification.badge'].with_user(self.user_demo.id).search([]))

        self.env['gamification.challenge.line'].create({
            'challenge_id': challenge.id,
            'definition_id': sum_goal.id,
            'condition': 'higher',
            'target_goal': existing_badges_count + 1,
        })

        challenge.action_start()
        self.assertEqual(challenge.state, 'inprogress', "Challenge failed to start")

        goal = self.env['gamification.goal'].search([
            ('user_id', '=', self.user_demo.id),
            ('definition_id', '=', sum_goal.id)
        ])
        self.assertLess(goal.current, goal.target_goal, "Current goal should be less than the target goal")
        self.assertEqual(goal.state, 'inprogress')

        badge = self.env['gamification.badge'].create({
            'name': self.user_demo.name + " triggered",
            'rule_auth': 'users',
            'rule_auth_user_ids': self.user_demo,
        })

        badge_user_wizard = self.env['gamification.badge.user.wizard'].create({
            'user_id': self.user_demo.id,
            'badge_id': badge.id,
        })
        badge_user_wizard.action_grant_badge()

        goal.update_goal()
        self.assertEqual(goal.current, goal.target_goal, "Current goal should be equal to the target goal")
        self.assertEqual(goal.state, 'reached')

    def test_send_report_in_ranking(self):
        gamification_model = self.env['ir.model']._get_id('gamification.badge')
        field = self.env['ir.model.fields'].search([('model', '=', 'gamification.badge'), ('name', '=', 'rule_max_number')], limit=1)

        sum_goal = self.env['gamification.goal.definition'].create({
            'name': 'test1',
            'computation_mode': 'sum',
            'model_id': gamification_model,
            'field_id': field.id
        })

        challenge = self.env['gamification.challenge'].create({
            'name': 'test1',
            'state': 'draft',
            'user_domain': '[("active", "=", True)]',
            'reward_id': 1,
            'visibility_mode': 'ranking'
        })

        self.env['gamification.challenge.line'].create({
            'challenge_id': challenge.id,
            'definition_id': sum_goal.id,
            'condition': 'higher',
            'target_goal': 1
        })

        challenge.action_start()
        current_date = datetime.datetime.now()

        with freeze_time(current_date):
            challenge.action_report_progress()

            self.assertEqual(
                challenge.state,
                'inprogress',
                "Challenge failed to start",
            )

            self.assertEqual(
                challenge.last_report_date,
                current_date.date(),
                "Challenge last report date is not as expected"
            )

    def test_manual_goal_remind_update(self):
        manual_goal = self.env['gamification.goal.definition'].create({
            'name': 'Manual Goal',
            'computation_mode': 'manually',
        })
        challenge = self.env['gamification.challenge'].create({
            'name': 'Manual Challenge',
            'user_domain': False,
            'user_ids': [(6, 0, self.user_demo.ids)],
            'remind_update_delay': 1,
            'line_ids': [(0, 0, {'definition_id': manual_goal.id, 'target_goal': 10})],
        })
        challenge.action_start()
        goal = self.env['gamification.goal'].search([('challenge_id', '=', challenge.id)])
        self.assertEqual(goal.user_id, self.user_demo)
        goal.current = 3  # updated once, then forgotten

        with freeze_time(datetime.date.today() + timedelta(days=2)):
            goal.update_goal()
        self.assertTrue(goal.to_update)
        self.assertTrue(self.env['mail.message'].search([
            ('partner_ids', 'in', self.user_demo.partner_id.ids),
            ('body', 'ilike', 'You have not updated your progress'),
        ]))


class test_badge_wizard(TestGamificationCommon, MailCase):

    def test_grant_badge(self):
        wiz = self.env['gamification.badge.user.wizard'].create({
            'user_id': self.env.user.id,
            'badge_id': self.badge_good_job.id,
        })
        with self.assertRaises(UserError, msg="A user cannot grant a badge to himself"):
            wiz.action_grant_badge()
        wiz.user_id = self.robot.id
        self.assertTrue(wiz.action_grant_badge(), "Could not grant badge")

        self.assertEqual(self.badge_good_job.stat_this_month, 1)

    def test_grant_badge_mail_lang(self):
        test_user = mail_new_test_user(
            self.env, login='test',
            name='Test User', email='test@example.com',
        )
        self.env['res.lang']._activate_lang('fr_BE')
        self.user_demo.lang = 'fr_BE'

        badge = self.env['gamification.badge'].create({'name': 'New Badge'})
        self.badge_good_job.with_context(lang='fr_BE').name = 'Bravo !'
        template = self.env.ref('gamification.email_template_badge_received')
        template.body_html = '<div>mail in EN</div>'
        template.with_context(lang='fr_BE').body_html = '<div>email en FR</div>'

        wiz = self.env['gamification.badge.user.wizard'].create([{
            'user_id': test_user.id,
            'badge_id': badge.id,
        }, {
            'user_id': self.user_demo.id,
            'badge_id': self.badge_good_job.id,
        }])
        with self.mock_mail_gateway():
            wiz.action_grant_badge()

        self.assertEqual(len(self._mails), 2)
        mails_by_email = {
            mail['email_to'][0]: mail
            for mail in self._mails
            if len(mail['email_to']) == 1
        }
        self.assertIn(test_user.email_formatted, mails_by_email)
        self.assertIn(self.user_demo.email_formatted, mails_by_email)

        self.assertIn('New Badge', mails_by_email[test_user.email_formatted]['subject'])
        self.assertIn('Bravo !', mails_by_email[self.user_demo.email_formatted]['subject'])
        self.assertIn('mail in EN', mails_by_email[test_user.email_formatted]['body'])
        self.assertIn('email en FR', mails_by_email[self.user_demo.email_formatted]['body'])
