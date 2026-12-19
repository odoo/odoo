from markupsafe import Markup
from unittest.mock import patch

from odoo import SUPERUSER_ID
from odoo.addons.mail.models import mail_message as mail_message_module
from odoo.addons.mail.tests.common import mail_new_test_user, MailCommon
from odoo.addons.test_mail.models.mail_test_access import MailTestAccess
from odoo.addons.test_mail.models.test_mail_models import MailTestSimple
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tools import mute_logger
from odoo.tests import HttpCase, tagged


class MessageAccessCommon(MailCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.user_public = mail_new_test_user(
            cls.env,
            groups='base.group_public',
            login='bert',
            name='Bert Tartignole',
        )
        cls.user_portal = mail_new_test_user(
            cls.env,
            groups='base.group_portal',
            login='chell',
            name='Chell Gladys',
        )
        cls.user_portal_2 = mail_new_test_user(
            cls.env,
            groups='base.group_portal',
            login='portal2',
            name='Chell Gladys',
        )

        cls.test_subtype_access_internal = cls.env['mail.message.subtype'].create([
            {
                'internal': True,
                'name': 'Test Internal',
            },
        ])

        (
            cls.record_public, cls.record_portal, cls.record_portal_ro,
            cls.record_followers,
            cls.record_internal, cls.record_internal_ro,
            cls.record_admin
        ) = cls.env['mail.test.access'].create([
            {'access': 'public', 'name': 'Public Record'},
            {'access': 'logged', 'name': 'Portal Record'},
            {'access': 'logged_ro', 'name': 'Portal RO Record'},
            {'access': 'followers', 'name': 'Followers Record'},
            {'access': 'internal', 'name': 'Internal Record'},
            {'access': 'internal_ro', 'name': 'Internal Readonly Record'},
            {'access': 'admin', 'name': 'Admin Record'},
        ])
        for record in (cls.record_public + cls.record_portal + cls.record_portal_ro + cls.record_followers +
                       cls.record_internal + cls.record_internal_ro + cls.record_admin):
            record.message_post(
                body='Test Comment',
                message_type='comment',
                subtype_id=cls.env.ref('mail.mt_comment').id,
            )
            record.message_post(
                body='Test Answer',
                message_type='comment',
                subtype_id=cls.env.ref('mail.mt_comment').id,
            )


@tagged('mail_message', 'security', 'post_install', '-at_install')
class TestMailMessageAccess(MessageAccessCommon):

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_assert_initial_values(self):
        """ Just ensure tests data """
        for record in (
            self.record_public + self.record_portal + self.record_portal_ro + self.record_followers +
            self.record_internal + self.record_internal_ro + self.record_admin):
            self.assertFalse(record.message_follower_ids)
            self.assertEqual(len(record.message_ids), 3)

            for index, msg in enumerate(record.message_ids):
                body = ['<p>Test Answer</p>', '<p>Test Comment</p>', '<p>Mail Access Test created</p>'][index]
                message_type = ['comment', 'comment', 'notification'][index]
                subtype_id = [self.env.ref('mail.mt_comment'), self.env.ref('mail.mt_comment'), self.env.ref('mail.mt_note')][index]
                self.assertEqual(msg.author_id, self.partner_root)
                self.assertEqual(msg.body, body)
                self.assertEqual(msg.message_type, message_type)
                self.assertFalse(msg.notified_partner_ids)
                self.assertFalse(msg.partner_ids)
                self.assertEqual(msg.subtype_id, subtype_id)

        # public user access check
        for allowed in self.record_public:
            allowed.with_user(self.user_public).fetch(['name'])
        for forbidden in self.record_portal + self.record_portal_ro + self.record_followers + self.record_internal + self.record_internal_ro + self.record_admin:
            with self.assertRaises(AccessError):
                forbidden.with_user(self.user_public).fetch(['name'])
        for forbidden in self.record_public + self.record_portal + self.record_portal_ro + self.record_followers + self.record_internal + self.record_internal_ro + self.record_admin:
            with self.assertRaises(AccessError):
                forbidden.with_user(self.user_public).write({'name': 'Update'})

        # portal user access check
        for allowed in self.record_public + self.record_portal + self.record_portal_ro:
            allowed.with_user(self.user_portal).fetch(['name'])
        for forbidden in self.record_internal + self.record_internal_ro + self.record_admin:
            with self.assertRaises(AccessError):
                forbidden.with_user(self.user_portal).fetch(['name'])
        for allowed in self.record_portal:
            allowed.with_user(self.user_portal).write({'name': 'Update'})
        for forbidden in self.record_public + self.record_portal_ro + self.record_followers + self.record_internal + self.record_internal_ro + self.record_admin:
            with self.assertRaises(AccessError):
                forbidden.with_user(self.user_portal).write({'name': 'Update'})
        self.record_followers.message_subscribe(self.user_portal.partner_id.ids)
        self.record_followers.with_user(self.user_portal).fetch(['name'])
        self.record_followers.with_user(self.user_portal).write({'name': 'Update'})

        # internal user access check
        for allowed in self.record_public + self.record_portal + self.record_portal_ro + self.record_followers + self.record_internal + self.record_internal_ro:
            allowed.with_user(self.user_employee).fetch(['name'])
        for forbidden in self.record_admin:
            with self.assertRaises(AccessError):
                forbidden.with_user(self.user_employee).fetch(['name'])
        for allowed in self.record_public + self.record_portal + self.record_portal_ro + self.record_followers + self.record_internal:
            allowed.with_user(self.user_employee).write({'name': 'Update'})
        for forbidden in self.record_internal_ro + self.record_admin:
            with self.assertRaises(AccessError):
                forbidden.with_user(self.user_employee).write({'name': 'Update'})

        # elevated user access check
        for allowed in self.record_public + self.record_portal + self.record_portal_ro + self.record_followers + self.record_internal + self.record_internal_ro + self.record_admin:
            allowed.with_user(self.user_admin).fetch(['name'])

    # ------------------------------------------------------------
    # CREATE
    # - Criterions
    #  - "private message" (no model, no res_id) -> deprecated
    #  - follower of document
    #  - document-based (write or create, using '_mail_get_operation_for_mail_message_operation'
    #    hence '_mail_post_access' by default)
    #  - notified of parent message
    # ------------------------------------------------------------

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_access_create(self):
        """ Test 'group_user' creation rules """
        # prepare 'notified of parent' condition
        admin_msg, admin_msg_cc = self.record_admin.message_ids[-1], self.record_admin.message_ids[-2]
        admin_msg.write({'partner_ids': [(4, self.user_employee.partner_id.id)]})
        admin_msg_cc.write({'partner_cc_ids': [(4, self.user_employee.partner_id.id)]})

        # prepare 'followers' condition
        record_admin_fol = self.env['mail.test.access'].create({
            'access': 'admin',
            'name': 'Admin Record Follower',
        })
        record_admin_fol.message_subscribe(self.user_employee.partner_id.ids)

        for record, msg_vals, should_crash, reason in [
            # private-like
            (self.env["mail.test.access"], {}, False, 'Private message like is ok'),
            # document based
            (self.record_internal, {}, False, 'W Access on record'),
            (self.record_internal, {'message_type': 'notification'}, False, 'W Access on record, notification does not change anything'),
            (self.record_internal_ro, {}, True, 'No W Access on record'),
            (self.record_admin, {}, True, 'No access on record (and not notified on first message)'),
            (record_admin_fol, {
                'reply_to': 'avoid.catchall@my.test.com',  # otherwise crashes
            }, True, 'No access on record > followers'),
            # parent based
            (self.record_admin, {  # note: force reply_to normally computed by message_post avoiding ACLs issues
                'parent_id': admin_msg.id,
            }, False, 'No access on record but reply to notified parent'),
            (self.record_admin, {
                'parent_id': admin_msg_cc.id,
            }, False, 'No access on record but reply to notified parent'),
            (self.record_internal_ro, {
                'parent_id': admin_msg.id,
            }, True, 'Notified parent is on another record'),
        ]:
            with self.subTest(record=record, msg_vals=msg_vals, reason=reason):
                final_vals = dict(
                    {
                        'body': 'Test',
                        'message_type': 'comment',
                        'subtype_id': self.env.ref('mail.mt_comment').id,
                    }, **msg_vals
                )
                if should_crash:
                    with self.assertRaises(AccessError):
                        self.env['mail.message'].with_user(self.user_employee).create({
                            'model': record._name if record else False,
                            'res_id': record.id if record else False,
                            **final_vals,
                        })
                    if record:
                        with self.assertRaises(AccessError):
                            record.with_user(self.user_employee).message_post(
                                **final_vals,
                            )
                else:
                    _message = self.env['mail.message'].with_user(self.user_employee).create({
                        'model': record._name if record else False,
                        'res_id': record.id if record else False,
                        **final_vals,
                    })
                    if record:
                        # TDE note: due to parent_id flattening, doing message_post
                        # with parent_id which should allow posting crashes, as
                        # parent_id is changed to an older message the employee cannot
                        # access. Won't fix that in stable.
                        if record == self.record_admin and 'parent_id' in msg_vals:
                            continue
                        record.with_user(self.user_employee).message_post(
                            **final_vals,
                        )

    def test_access_create_customized(self):
        """ Test '_mail_get_operation_for_mail_message_operation' support """
        record = self.env['mail.test.access.custo'].with_user(self.user_employee).create({'name': 'Open'})
        for user in self.user_employee + self.user_portal:
            with self.subTest(user_name=user.name):
                _message = record.with_user(user).message_post(
                    # attachments=[('Attachment', b'My attachment')],  # TDE FIXME: incoherency between message and attachment check
                    body='A message',
                    subtype_id=self.env.ref('mail.mt_comment').id,
                )
        # lock -> see '_get_mail_message_access'
        record.write({'is_locked': True})
        record.invalidate_model()
        for user in self.user_employee + self.user_portal:
            with self.subTest(user_name=user.name):
                with self.assertRaises(AccessError):
                    _message = record.with_user(user).message_post(
                        body='Another portal message',
                        subtype_id=self.env.ref('mail.mt_comment').id,
                    )
        # readonly -> "read" access sufficient on unlocked records, see '_get_mail_message_access'
        record.sudo().write({'is_locked': False, 'is_readonly': True})
        record.invalidate_model()
        for user in self.user_employee + self.user_portal:
            with self.subTest(user_name=user.name):
                # cannot write
                with self.assertRaises(AccessError):
                    record.with_user(user).write({'name': 'Can Update'})
                # can post
                _message = record.with_user(user).message_post(
                    # attachments=[('Attachment', b'My attachment')],  # TDE FIXME: incoherency between message and attachment check
                    body='Another portal message',
                    subtype_id=self.env.ref('mail.mt_comment').id,
                )
                # controller check
                self.authenticate(user.login, user.login)
                res = self.make_jsonrpc_request(
                    route="/mail/message/post",
                    params={
                        'thread_model': record._name,
                        'thread_id': record.id,
                        'post_data': {
                            'body': "Test",
                        },
                    },
                )
                self.assertEqual(len(res['store_data']['mail.message']), 1)

    def test_access_create_mail_post_access(self):
        """ Test 'mail_post_access' support that allows creating a message with
        other rights than 'write' access on document """
        for post_value, should_crash in [
            ('read', False),
            ('write', True),
        ]:
            with self.subTest(post_value=post_value):
                with patch.object(MailTestAccess, '_mail_post_access', post_value):
                    if should_crash:
                        with self.assertRaises(AccessError):
                            self.env['mail.message'].with_user(self.user_employee).create({
                                'model': self.record_internal_ro._name,
                                'res_id': self.record_internal_ro.id,
                                'body': 'Test',
                            })
                    else:
                        self.env['mail.message'].with_user(self.user_employee).create({
                            'model': self.record_internal_ro._name,
                            'res_id': self.record_internal_ro.id,
                            'body': 'Test',
                        })

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_access_create_portal(self):
        """ Test group_portal creation rules """
        # prepare 'notified of parent' condition
        admin_msg = self.record_admin.message_ids[-1]
        admin_msg.write({'partner_ids': [(4, self.user_portal.partner_id.id)]})

        # prepare 'followers' condition
        record_admin_fol = self.env['mail.test.access'].create({
            'access': 'admin',
            'name': 'Admin Record',
        })
        record_admin_fol.message_subscribe(self.user_portal.partner_id.ids)

        for record, msg_vals, should_crash, reason in [
            # private-like
            (self.env["mail.test.access"], {}, False, 'Private message like is ok'),
            # document based
            (self.record_portal, {}, False, 'W Access on record'),
            (self.record_portal_ro, {}, True, 'No W Access on record'),
            (self.record_internal, {}, True, 'No R/W Access on record'),
            (record_admin_fol, {
                'reply_to': 'avoid.catchall@my.test.com',  # otherwise crashes
            }, True, 'No access on record > followers'),
            # parent based
            (self.record_admin, {
                'parent_id': admin_msg.id,
            }, False, 'No access on record but reply to notified parent'),
            (self.record_internal, {
                'parent_id': admin_msg.id,
            }, True, 'Notified parent is on another record'),
            # internal = forbidden (internal users only)
            (self.record_portal, {'is_internal': True}, True, 'Internal subtype always forbidden'),
            (self.record_portal, {'is_internal': True, 'message_type': 'notification'}, True, 'Automatic log not accepted'),
            (self.record_portal, {'subtype_id': self.env.ref('mail.mt_note').id}, True, 'Internal flag always forbidden'),
            (self.record_portal, {'subtype_id': self.test_subtype_access_internal.id}, True, 'Internal flag (custom subtype) always forbidden'),
            (self.record_portal, {'message_type': 'notification', 'subtype_id': self.test_subtype_access_internal.id}, True, 'Automatic log not accepted'),
            (self.record_portal, {'subtype_id': False}, True, 'No subtype = internal = always forbidden'),
        ]:
            with self.subTest(record=record, msg_vals=msg_vals, reason=reason):
                if should_crash:
                    with self.assertRaises(AccessError):
                        self.env['mail.message'].with_user(self.user_portal).create({
                            'model': record._name if record else False,
                            'res_id': record.id if record else False,
                            'body': 'Test',
                            'message_type': 'comment',
                            'subtype_id': self.env.ref('mail.mt_comment').id,
                            **msg_vals,
                        })
                else:
                    _message = self.env['mail.message'].with_user(self.user_portal).create({
                        'model': record._name if record else False,
                        'res_id': record.id if record else False,
                        'body': 'Test',
                        'message_type': 'comment',
                        'subtype_id': self.env.ref('mail.mt_comment').id,
                        **msg_vals,
                    })

        # check '_mail_post_access', reducing W to R
        with patch.object(MailTestAccess, '_mail_post_access', 'read'):
            _message = self.env['mail.message'].with_user(self.user_portal).create({
                'model': self.record_portal._name,
                'res_id': self.record_portal.id,
                'body': 'Test',
                'subtype_id': self.env.ref('mail.mt_comment').id,
            })

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_access_create_public(self):
        """ Public can never create messages """
        for record in [
            self.env['mail.test.access'],  # old private message: no document
            self.record_public,  # read access
            self.record_portal,  # read access
        ]:
            with self.subTest(record=record):
                # can never create message, simple
                with self.assertRaises(AccessError):
                    self.env['mail.message'].with_user(self.user_public).create({
                        'model': record._name if record else False,
                        'res_id': record.id if record else False,
                        'body': 'Test',
                    })

    @mute_logger('odoo.tests')
    def test_access_create_wo_parent_access(self):
        """ Purpose is to test posting a message on a record whose first message / parent
        is not accessible by current user. This cause issues notably when computing
        references, checking ancestors message_ids. """
        test_record = self.env['mail.test.simple'].create({
            'email_from': 'ignasse@example.com',
            'name': 'Test',
        })
        create_log_msg = test_record.message_ids
        partner_1 = self.env['res.partner'].create({
            'name': 'Not Jitendra Prajapati',
            'email': 'not.jitendra@mycompany.example.com',
        })
        test_record.message_subscribe((partner_1 | self.user_admin.partner_id).ids)

        message = test_record.message_post(
            body=Markup('<p>This is First Message</p>'),
            message_type='comment',
            subject='Subject',
            subtype_xmlid='mail.mt_note',
        )
        # portal user have no rights to read the message
        with self.assertRaises(AccessError):
            message.with_user(self.user_portal).fetch(['subject', 'body'])

        with patch.object(MailTestSimple, '_access_domain', return_value=Domain.TRUE):
            with self.assertRaises(AccessError):
                message.with_user(self.user_portal).fetch(['subject', 'body'])

            # parent message is accessible to references notification mail values
            # for _notify method and portal user have no rights to send the message for this model
            with self.mock_mail_gateway():
                new_msg = test_record.with_user(self.user_portal).message_post(
                    body='<p>This is Second Message</p>',
                    subject='Subject',
                    parent_id=message.id,
                    mail_auto_delete=False,
                    message_type='comment',
                    subtype_xmlid='mail.mt_comment',
                )
            self.assertEqual(new_msg.sudo().parent_id, message)

            # even if the portal user can notify the partner, he cannot read his email
            partner_1.invalidate_recordset()
            with self.assertRaises(AccessError):
                partner_1.with_user(self.user_portal).email

            notification = self.env["mail.notification"].with_user(self.user_portal).search(
                [('res_partner_id', '=', partner_1.id)])
            self.assertEqual(len(notification), 1)
            with self.assertRaises(AccessError):
                notification.mail_email_address

        new_mail = self.env['mail.mail'].sudo().search([
            ('mail_message_id', '=', new_msg.id),
        ])
        self.assertEqual(
            new_mail.references, f'{create_log_msg.message_id} {message.message_id} {new_msg.message_id}',
            'References should not include message parent message_id, even if internal note, to help thread formation')
        self.assertTrue(new_mail)
        self.assertEqual(new_msg.parent_id, message)
        self.assertEqual(notification.sudo().mail_email_address, partner_1.email_normalized)

    # ------------------------------------------------------------
    # READ
    # - Criterions
    #  - author
    #  - creator (might post on behalf of someone else)
    #  - recipients / notified
    #  - document-based: read, using '_mail_get_operation_for_mail_message_operation'
    # - share users: limited to 'not internal' (flag or subtype)
    # ------------------------------------------------------------

    def test_access_read(self):
        """ Read access check for internal users. """
        for msg, msg_vals, should_crash, reason in [
            # document based
            (self.record_internal.message_ids[0], {}, False, 'R Access on record'),
            (self.record_internal_ro.message_ids[0], {}, False, 'R Access on record'),
            (self.record_admin.message_ids[0], {}, True, 'No access on record'),
            # author
            (self.record_admin.message_ids[0], {
                'author_id': self.user_employee.partner_id.id,
            }, False, 'Author > no access on record'),
            (self.record_admin.message_ids[0], {
                'create_uid': self.user_employee.id,
            }, False, 'Creator > no access on record'),
            # notified
            (self.record_admin.message_ids[0], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_employee.partner_id.id,
                })],
            }, False, 'Notified > no access on record'),
            (self.record_admin.message_ids[0], {
                'partner_ids': [(4, self.user_employee.partner_id.id)],
            }, False, 'Recipients To > no access on record'),
            (self.record_admin.message_ids[0], {
                'partner_cc_ids': [(4, self.user_employee.partner_id.id)],
            }, False, 'Recipients Cc > no access on record'),
        ]:
            original_vals = {
                'author_id': msg.author_id.id,
                'notification_ids': [(6, 0, {})],
                'parent_id': msg.parent_id.id,
            }
            with self.subTest(msg=msg, reason=reason):
                if 'create_uid' in msg_vals:
                    self.patch(self.env.registry, 'ready', False)
                    msg.with_user(SUPERUSER_ID).write(msg_vals)
                    self.patch(self.env.registry, 'ready', True)
                    self.assertEqual(msg.create_uid.id, msg_vals['create_uid'])
                elif msg_vals:
                    msg.write(msg_vals)
                if should_crash:
                    with self.assertRaises(AccessError):
                        msg.with_user(self.user_employee).fetch(['body'])
                else:
                    msg.with_user(self.user_employee).fetch(['body'])
                if msg_vals:
                    msg.write(original_vals)

    def test_access_read_customized(self):
        """ Test '_mail_get_operation_for_mail_message_operation' support """
        records = self.env['mail.test.access.custo'].with_user(self.user_admin).create([
            {'name': 'Open'},
            {'name': 'Open RO', 'is_readonly': True},
            {'is_locked': True, 'name': 'Locked'},
        ])
        messages_all = self.env['mail.message']
        for record in records:
            messages_all += record.with_user(self.user_admin).message_post(
                body=f'AnchorForTest / A message from {self.user_admin.name} on {record.name}',
                subtype_id=self.env.ref('mail.mt_comment').id,
            )
        # authored message on locked: readable through ACLs (author), not through document access
        msg_author = records[2].message_post(
            author_id=self.partner_employee.id, body='Authored', subtype_id=self.env.ref('mail.mt_comment').id,
        )

        # lock -> see '_get_mail_message_access', cannot read locked message
        # without write access, with is not granted for employees
        with self.assertRaises(AccessError):  # write access not granted on locked -> cannot read message
            messages_all[2].with_user(self.user_employee).fetch(['subject'])
        # write access not granted on locked but author -> can read message
        msg_author.with_user(self.user_employee).fetch(['subject'])
        with self.assertRaises(AccessError):  # also working in case of batch ok / not ok
            messages_all.with_user(self.user_employee).fetch(['subject'])
        messages_all[0].with_user(self.user_employee).fetch(['subject'])
        messages_all[1].with_user(self.user_employee).fetch(['subject'])  # can read message of readonly

        # '_get_with_access' (controllers, on sudo-ed messages) applies the same rules, also in batch
        messages_su = (messages_all + msg_author).with_user(self.user_employee).sudo()
        self.assertFalse(messages_su[2]._get_with_access(), 'Write access not granted on locked')
        self.assertEqual(messages_su[3]._get_with_access(), msg_author, 'Write access not granted on locked, but author')
        valid = self.env['mail.message'].sudo()
        for msg_su in messages_su:
            if msg_su._get_with_access():
                valid += msg_su
        # batch mixes messages granted by ACLs and by document access: an inaccessible message
        # in the batch should not drop messages granted by ACLs only (here: authored one)
        self.assertEqual(valid, messages_all[:2] + msg_author)
        messages_su_with_access = messages_su._get_with_access()
        self.assertEqual(messages_su_with_access, valid, 'Batch version = concatenation of singleton version')
        self.assertTrue(messages_su_with_access.env.su, 'Result keeps caller env, used as sudo by controllers')

        with self.assertRaises(AccessError):  # fetch should be symmetric to read
            _message = messages_all[2].with_user(self.user_employee).copy_data()

        with self.assertRaises(AccessError):  # no write access at all
            messages_all.with_user(self.user_portal).fetch(['subject'])
        messages_all.with_user(self.user_admin).fetch(['subject'])

    def test_access_read_params_invalid(self):
        """ Access parameters are limited and enforced (document-specific), including
        when access is granted without them (admin, author). """
        message_su = self.record_portal.message_ids[0].sudo()
        message_su.author_id = self.partner_employee
        for user in self.user_admin + self.user_employee + self.user_portal:
            with self.subTest(user=user.name), self.assertRaises(ValueError):
                message_su.with_user(user)._get_with_access(invalid_param=True)

    def test_access_read_orphan(self):
        """ Message of a removed document is not accessible, and does not crash
        access check of other messages checked in batch. """
        record, removed = self.env['mail.test.access.custo'].create([{'name': 'Open'}, {'name': 'Removed'}])
        removed_id = removed.id
        removed.unlink()
        message = record.message_post(body='Valid', subtype_id=self.env.ref('mail.mt_comment').id)
        orphan = self.env['mail.message'].create({
            'body': 'Orphan', 'model': 'mail.test.access.custo', 'res_id': removed_id,
        })
        messages_su = (message + orphan).with_user(self.user_employee).sudo()
        self.assertFalse(messages_su[1]._get_with_access())
        self.assertEqual(messages_su[0]._get_with_access(), message)
        self.assertEqual(messages_su._get_with_access(), message)

    def test_access_read_portal(self):
        """ Read access check for portal users """
        for msg, msg_vals, should_crash, reason in [
            # document based
            (self.record_portal.message_ids[0], {}, False, 'Access on record'),
            (self.record_internal.message_ids[0], {}, True, 'No access on record'),
            # author
            (self.record_internal.message_ids[0], {
                'author_id': self.user_portal.partner_id.id,
            }, False, 'Author > no access on record'),
            # notified
            (self.record_admin.message_ids[0], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_portal.partner_id.id,
                })],
            }, False, 'Notified > no access on record'),
            # Recipients To
            (self.record_admin.message_ids[0], {
                'partner_ids': [(4, self.user_portal.partner_id.id)],
            }, False, 'Recipients To > no access on record'),
            # Recipients Cc
            (self.record_admin.message_ids[0], {
                'partner_cc_ids': [(4, self.user_portal.partner_id.id)],
            }, False, 'Recipients Cc > no access on record'),
            # forbidden: internal (subtype / message)
            (self.record_portal.message_ids[0], {
                'subtype_id': self.env.ref('mail.mt_note').id,
            }, True, 'Note (comment) cannot be read by portal users'),
            (self.record_portal.message_ids[0], {
                'subtype_id': self.test_subtype_access_internal.id,
            }, True, 'Internal subtype (comment) cannot be read by portal users'),
            (self.record_portal.message_ids[0], {
                'message_type': 'email_outgoing',
                'subtype_id': self.env.ref('mail.mt_note').id,
            }, True, 'Note (email_outgoing) cannot be read by portal users'),
            (self.record_portal.message_ids[0], {
                'subtype_id': False,
            }, True, 'Pure log (no subtype, even comment) cannot be read by portal users'),
            (self.record_portal.message_ids[0], {
                'is_internal': True,
            }, True, 'Internal message (comment) cannot be read by portal users'),
            (self.record_portal.message_ids[0], {
                'is_internal': True,
                'message_type': 'notification',
            }, True, 'Internal message (notification) cannot be read by portal users'),
            # forbidden: other
            (self.record_portal.message_ids[0], {
                'message_type': 'user_notification',
            }, True, 'User notifications for other people can never be read by portal users'),
        ]:
            original_vals = {
                'author_id': msg.author_id.id,
                'is_internal': False,
                'message_type': msg.message_type,
                'notification_ids': [(6, 0, {})],
                'parent_id': msg.parent_id.id,
                'subtype_id': self.env.ref('mail.mt_comment').id,
            }
            with self.subTest(msg=msg, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)

                self.env.invalidate_all()
                self.env.transaction.invalidate_access_cache()
                if should_crash:
                    with self.assertRaises(AccessError):
                        msg.with_user(self.user_portal).read(['body'])
                else:
                    msg.with_user(self.user_portal).read(['body'])
                if msg_vals:
                    msg.write(original_vals)
                    self.env.invalidate_all()

    def test_access_read_public(self):
        """ Read access check for public users """
        for msg, msg_vals, should_crash, reason in [
            # document based
            (self.record_public.message_ids[0], {}, True, 'Public NoRead > Access on record'),
            (self.record_portal.message_ids[0], {}, True, 'No access on record'),
            (self.record_admin.message_ids[0], {}, True, 'No access on record'),
            # author
            (self.record_internal.message_ids[0], {
                'author_id': self.user_public.partner_id.id,
            }, True, 'Public NoRead > Author > no access on record'),
            # Recipient To
            (self.record_admin.message_ids[0], {
                'partner_ids': [(4, self.user_public.partner_id.id)],
            }, True, 'Public NoRead > Recipients To > no access on record'),
            # Recipients Cc
            (self.record_admin.message_ids[0], {
                'partner_cc_ids': [(4, self.user_public.partner_id.id)],
            }, True, 'Public NoRead > Recipients Cc > no access on record'),
            # forbidden
            (self.record_public.message_ids[0], {
                'subtype_id': self.env.ref('mail.mt_note').id,
            }, True, 'Note cannot be read by public users'),
            (self.record_public.message_ids[0], {
                'is_internal': True,
            }, True, 'Internal message cannot be read by public users'),
            # notified
            (self.record_admin.message_ids[0], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_public.partner_id.id,
                })],
            }, True, 'Public NoRead > Notified > no access on record'),
        ]:
            original_vals = {
                'author_id': msg.author_id.id,
                'is_internal': False,
                'message_type': msg.message_type,
                'notification_ids': [(6, 0, {})],
                'parent_id': msg.parent_id.id,
                'subtype_id': self.env.ref('mail.mt_comment').id,
            }
            with self.subTest(msg=msg, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)

                self.env.invalidate_all()
                if should_crash:
                    with self.assertRaises(AccessError):
                        msg.with_user(self.user_public).fetch(['body'])
                else:
                    msg.with_user(self.user_public).fetch(['body'])
                if msg_vals:
                    msg.write(original_vals)
                    self.env.invalidate_all()

        # quick check on controller fetch shared messages of readable documents
        self.authenticate(None, None)
        res = self.make_jsonrpc_request(
            "/mail/store",
            {
                "fetch_params": [["/mail/thread/messages", {
                    "thread_model": self.record_public._name,
                    "thread_id": self.record_public.id,
                }]],
            }
        )
        self.assertEqual({m["id"] for m in res["mail.message"]}, set(self.record_public.message_ids[:2].ids))  # not creation note

    # ------------------------------------------------------------
    # UNLINK
    # - Criterion: document-based (write or create), using '_mail_get_operation_for_mail_message_operation'
    # ------------------------------------------------------------

    def test_access_unlink(self):
        """ Unlink access check for internal users """
        for msg, msg_vals, should_crash, reason in [
            # document based
            (self.record_internal.message_ids[0], {}, False, 'W Access on record'),
            (self.record_internal_ro.message_ids[0], {}, True, 'R Access on record'),
            # notified
            (self.record_admin.message_ids[0], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_employee.partner_id.id,
                })],
            }, True, 'Even notified, cannot remove'),
        ]:
            with self.subTest(msg=msg, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)
                if should_crash:
                    with self.assertRaises(AccessError):
                        msg.with_user(self.user_employee).unlink()
                else:
                    msg.with_user(self.user_employee).unlink()

    def test_access_unlink_portal(self):
        """ Portal users cannot remove messages, whatever their access on the
        document or the message. """
        for msg, msg_vals, reason in [
            # document based
            (self.record_portal.message_ids[0], {}, 'W Access on record'),
            (self.record_portal_ro.message_ids[0], {}, 'R Access on record'),
            # author
            (self.record_portal.message_ids[1], {
                'author_id': self.user_portal.partner_id.id,
            }, 'Author'),
            # notified
            (self.record_admin.message_ids[0], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_portal.partner_id.id,
                })],
            }, 'Even notified, cannot remove'),
        ]:
            with self.subTest(msg=msg, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)
                with self.assertRaises(AccessError):
                    msg.with_user(self.user_portal).unlink()

    # ------------------------------------------------------------
    # WRITE
    # - Criterions
    #   - author
    #   - recipients / notified
    #   - document-based (write or create), using '_mail_get_operation_for_mail_message_operation'
    # ------------------------------------------------------------

    def test_access_write(self):
        """ Test updating message content as internal user """
        for msg, msg_vals, should_crash, reason in [
            # document based
            (self.record_internal.message_ids[0], {}, False, 'W Access on record'),
            (self.record_internal_ro.message_ids[0], {}, True, 'No W Access on record'),
            (self.record_admin.message_ids[0], {}, True, 'No access on record'),
            # author
            (self.record_admin.message_ids[0], {
                'author_id': self.user_employee.partner_id.id,
            }, False, 'Author > no access on record'),
            # Recipients To
            (self.record_admin.message_ids[0], {
                'partner_ids': [(4, self.user_employee.partner_id.id)],
            }, False, 'Recipients To > no access on record'),
            # Recipients Cc
            (self.record_admin.message_ids[0], {
                'partner_cc_ids': [(4, self.user_employee.partner_id.id)],
            }, False, 'Recipients Cc > no access on record'),
            # notified
            (self.record_admin.message_ids[0], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_employee.partner_id.id,
                })],
            }, False, 'Notified > no access on record'),
        ]:
            original_vals = {
                'author_id': msg.author_id.id,
                'notification_ids': [(6, 0, {})],
                'parent_id': msg.parent_id.id,
            }
            with self.subTest(msg=msg, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)
                if should_crash:
                    with self.assertRaises(AccessError):
                        msg.with_user(self.user_employee).write({'body': 'Update'})
                else:
                    msg.with_user(self.user_employee).write({'body': 'Update'})
                if msg_vals:
                    msg.write(original_vals)

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_access_write_envelope(self):
        """ Test updating message envelope require some privileges """
        message = self.record_internal.with_user(self.user_employee).message_ids[0]
        message.write({'body': 'Update Me'})
        with self.assertRaises(AccessError):
            message.write({'model': 'res.partner'})
        # To change in 18+
        message.write({'partner_ids': [(4, self.user_portal_2.partner_id.id)]})
        with self.assertRaises(AccessError):
            message.write({'res_id': self.record_public.id})
        with self.assertRaises(AccessError):
            message.message_type = 'notification'
        # To change in 18+
        message.write({'notification_ids': [
            (0, 0, {'res_partner_id': self.user_portal_2.partner_id.id})
        ]})

        user_notification = self.env['mail.thread'].with_user(self.user_employee).message_notify(
            body='Test',
            model=self.record_admin._name,
            partner_ids=self.user_employee.partner_id.ids,
            res_id=self.record_admin.id,
        )
        with self.assertRaises(AccessError):
            user_notification.message_type = 'comment'

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_access_write_portal(self):
        """ Portal users cannot update messages directly, whatever their access
        on the document or the message: updates go through dedicated tools
        (see '_message_update_content'). """
        self.record_followers.message_subscribe(self.user_portal.partner_id.ids)
        for msg, msg_vals, reason in [
            # document based
            (self.record_portal.message_ids[0], {}, 'W Access on record'),
            (self.record_followers.message_ids[0], {}, 'Follower'),
            # author
            (self.record_portal.message_ids[1], {
                'author_id': self.user_portal.partner_id.id,
            }, 'Author'),
            # Recipients To
            (self.record_admin.message_ids[0], {
                'partner_ids': [(4, self.user_portal.partner_id.id)],
            }, 'Recipients To'),
            # notified
            (self.record_admin.message_ids[1], {
                'notification_ids': [(0, 0, {
                    'res_partner_id': self.user_portal.partner_id.id,
                })],
            }, 'Notified'),
        ]:
            with self.subTest(msg=msg, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)
                msg_asportal = msg.with_user(self.user_portal)
                msg_asportal.fetch(['body'])
                with self.assertRaises(AccessError):
                    msg_asportal.write({'body': 'Updated'})
                with self.assertRaises(AccessError):
                    msg_asportal.write({'is_internal': True})

    # ------------------------------------------------------------
    # SEARCH
    # ------------------------------------------------------------

    def test_search(self):
        """ Test custom 'search' implemented on 'mail.message' that replicates
        custom rules defined on 'read' override """
        base_msg_vals = {
            'message_type': 'comment',
            'model': self.record_internal._name,
            'res_id': self.record_internal.id,
            'subject': '_ZTest',
        }

        msgs = self.env['mail.message'].create([
            dict(base_msg_vals,
                 body='Private Comment (mention portal)',
                 model=False,
                 partner_ids=[(4, self.user_portal.partner_id.id)],
                 res_id=False,
                 subtype_id=self.ref('mail.mt_comment'),
                ),
            dict(base_msg_vals,
                 body='Internal Log',
                 subtype_id=False,
                ),
            dict(base_msg_vals,
                 body='Internal Note',
                 subtype_id=self.ref('mail.mt_note'),
                ),
            dict(base_msg_vals,
                 body='Internal Comment (mention portal)',
                 partner_ids=[(4, self.user_portal.partner_id.id)],
                 subtype_id=self.ref('mail.mt_comment'),
                ),
            dict(base_msg_vals,
                 body='Internal Comment (mention employee)',
                 partner_ids=[(4, self.user_employee.partner_id.id)],
                 subtype_id=self.ref('mail.mt_comment'),
                ),
            dict(base_msg_vals,
                 body='Internal Comment',
                 subtype_id=self.ref('mail.mt_comment'),
                ),
        ])
        msg_record_admin = self.env['mail.message'].create(dict(base_msg_vals,
            body='Admin Comment',
            model=self.record_admin._name,
            res_id=self.record_admin.id,
            subtype_id=self.ref('mail.mt_comment'),
        ))
        msg_record_portal = self.env['mail.message'].create(dict(base_msg_vals,
            body='Portal Comment',
            model=self.record_portal._name,
            res_id=self.record_portal.id,
            subtype_id=self.ref('mail.mt_comment'),
        ))
        msg_record_portal_internal = self.env['mail.message'].create(dict(base_msg_vals,
            body='Internal Comment on Portal',
            is_internal=True,
            model=self.record_portal._name,
            res_id=self.record_portal.id,
            subtype_id=self.ref('mail.mt_comment'),
        ))
        msg_record_public = self.env['mail.message'].create(dict(base_msg_vals,
            body='Public Comment',
            model=self.record_public._name,
            res_id=self.record_public.id,
            subtype_id=self.ref('mail.mt_comment'),
        ))
        msg_record_public_with_tracking = self.env['mail.message'].create(dict(base_msg_vals,
            body='Public Comment with Trackings',
            message_type='tracking',
            model=self.record_public._name,
            res_id=self.record_public.id,
            subtype_id=self.ref('mail.mt_comment'),
            tracking_value_ids=[(0, 0, {
                'field_id': self.env['ir.model.fields']._get('mail.test.access', 'name').id,
                'new_value_char': 'Tracked',
                'old_value_char': False,
            })],
        ))
        msg_record_public_internal = self.env['mail.message'].create(dict(base_msg_vals,
            body='Internal Comment on Public',
            is_internal=True,
            model=self.record_public._name,
            res_id=self.record_public.id,
            subtype_id=self.ref('mail.mt_comment'),
        ))

        for (test_user, add_domain), exp_messages in zip([
            (self.user_public, []),
            (self.user_portal, []),
            (self.user_employee, []),
            (self.user_employee, [('body', 'ilike', 'Internal')]),
            (self.user_admin, []),
        ], [
            # public: record with access but no tracking
            None,
            # portal: mentionned + record with access, if published
            msgs[0] + msgs[3] + msg_record_portal + msg_record_public,
            # employee
            msgs[1:6] + msg_record_portal + msg_record_portal_internal + msg_record_public + msg_record_public_with_tracking + msg_record_public_internal,
            msgs[1:6] + msg_record_portal_internal + msg_record_public_internal,
            msgs[1:] + msg_record_admin + msg_record_portal + msg_record_portal_internal + msg_record_public + msg_record_public_with_tracking + msg_record_public_internal,
        ]):
            with self.subTest(test_user=test_user.name, add_domain=add_domain):
                self.env.invalidate_all()
                domain = [
                    ("model", "in", [False, "mail.test.access"]),
                    ("subject", "like", "_ZTest"),
                    *add_domain,
                ]
                if exp_messages is None:
                    with self.assertRaises(AccessError):
                        self.env['mail.message'].with_user(test_user).search(domain)
                else:
                    self.assertEqual(self.env['mail.message'].with_user(test_user).search(domain), exp_messages)

    def test_search_customized(self):
        """ Test '_mail_get_operation_for_mail_message_operation' support in search """
        records = self.env['mail.test.access.custo'].with_user(self.user_admin).create([
            {'name': 'Open'},
            {'name': 'Open RO', 'is_readonly': True},  # internal can read thus search
            {'name': 'Soonish Locked'},
        ])
        messages_all = self.env['mail.message'].sudo()
        for user in self.user_employee + self.user_portal:
            for record in records:
                new = record.message_post(
                    body=f'AnchorForSearch / A message from {user.name}',
                    subtype_id=self.env.ref('mail.mt_comment').id,
                )
                messages_all += new.sudo()

        found_emp = self.env['mail.message'].with_user(self.user_employee).search([
            ('model', '=', 'mail.test.access.custo'),
            ('body', 'ilike', 'AnchorForSearch'),
        ])
        self.assertEqual(found_emp, messages_all)
        found_por = self.env['mail.message'].with_user(self.user_portal).search([
            ('model', '=', 'mail.test.access.custo'),
            ('body', 'ilike', 'AnchorForSearch'),
        ])
        self.assertEqual(found_por, messages_all)

        # lock -> locked records need 'write' access, as defined in '_get_mail_message_access'
        # hence messages are out of search, symmetrical to reading therm
        records[2].write({'is_locked': True, 'name': 'Locked !'})
        records[2].flush_recordset()
        self.env.transaction.invalidate_access_cache()
        found_emp = self.env['mail.message'].with_user(self.user_employee).search([
            ('model', '=', 'mail.test.access.custo'),
            ('body', 'ilike', 'AnchorForSearch'),
        ])
        self.assertEqual(found_emp, messages_all.filtered(lambda m: m.res_id != records[2].id), 'Should filter like read')
        found_emp.read(['subject'])
        found_por = self.env['mail.message'].with_user(self.user_portal).search([
            ('model', '=', 'mail.test.access.custo'),
            ('body', 'ilike', 'AnchorForSearch'),
        ])
        self.assertEqual(found_por, messages_all.filtered(lambda m: m.res_id != records[2].id), 'Should filter like read')
        found_por.read(['subject'])

    def test_search_needaction(self):
        message = self.record_internal.message_post(
            body="Test Notified",
            message_type="comment",
            partner_ids=self.user_employee.partner_id.ids,
            subtype_id=self.env.ref("mail.mt_comment").id,
        )
        self.patch(mail_message_module, "MAX_SEARCH_LIMIT", 2)
        messages = self.env["mail.message"].with_user(self.user_employee)
        self.assertEqual(messages.search([("needaction", "=", True)]), message)


@tagged('mail_message', 'security', 'post_install', '-at_install')
class TestMailMessageApi(MessageAccessCommon):
    """ Security of the main tools updating messages, as rights on messages
    themselves do not apply to them (see TestMailMessageAccess). """

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_access_pin(self):
        """ (Un)pinning a message requires the access to post on its document,
        reading the message is not sufficient. """
        for record, user, can_pin, reason in [
            (self.record_internal, self.user_employee, True, 'W Access on record'),
            (self.record_internal_ro, self.user_employee, False, 'R Access on record'),
            (self.record_portal, self.user_portal, True, 'W Access on record'),
            (self.record_portal_ro, self.user_portal, False, 'R Access on record'),
        ]:
            message = record.message_ids[0]
            record_asuser = record.with_user(user)
            with self.subTest(record=record.name, user=user.name, reason=reason):
                self.assertTrue(message.with_user(user).has_access('read'))
                if can_pin:
                    self.assertTrue(record_asuser.set_message_pin(message.id, True))
                    self.assertTrue(message.pinned_at)
                    self.assertTrue(record_asuser.set_message_pin(message.id, False))
                    self.assertFalse(message.pinned_at)
                else:
                    with self.assertRaises(AccessError):
                        record_asuser.set_message_pin(message.id, True)
                    self.assertFalse(message.pinned_at)

    def test_get_with_access_update(self):
        """ Update mode of '_get_with_access' (updating content through tools,
        see '_message_update_content') requires read access, then is reserved
        to authors and admins, whatever write access on the message or its
        document (see '_filter_messages_with_update_access'). """
        for msg, user, msg_vals, can_update, reason in [
            # internal
            (self.record_internal.message_ids[0], self.user_employee, {}, False, 'W Access on record'),
            (self.record_internal.message_ids[0], self.user_employee, {
                'partner_ids': [(4, self.user_employee.partner_id.id)],
            }, False, 'Recipient'),
            (self.record_internal.message_ids[0], self.user_employee, {
                'author_id': self.user_employee.partner_id.id,
            }, True, 'Author'),
            (self.record_admin.message_ids[0], self.user_employee, {
                'author_id': self.user_employee.partner_id.id,
            }, True, 'Author > no access on record'),
            (self.record_internal.message_ids[0], self.user_admin, {}, True, 'Admin'),
            # portal
            (self.record_portal.message_ids[0], self.user_portal, {}, False, 'W Access on record'),
            (self.record_portal.message_ids[0], self.user_portal, {
                'partner_ids': [(4, self.user_portal.partner_id.id)],
            }, False, 'Recipient'),
            (self.record_portal.message_ids[0], self.user_portal, {
                'author_id': self.user_portal.partner_id.id,
            }, True, 'Author'),
            (self.record_portal.message_ids[0], self.user_portal_2, {
                'author_id': self.user_portal.partner_id.id,
            }, False, 'Other author'),
            (self.record_internal.message_ids[0], self.user_portal, {
                'author_id': self.user_portal.partner_id.id,
                'is_internal': True,
            }, False, 'Author of non readable message'),
        ]:
            original_vals = {
                'author_id': msg.author_id.id,
                'is_internal': msg.is_internal,
                'partner_ids': [(6, 0, msg.partner_ids.ids)],
            }
            with self.subTest(msg=msg, user=user.name, reason=reason):
                if msg_vals:
                    msg.write(msg_vals)
                    self.env.invalidate_all()  # access fields are not recomputed on update
                msg_asuser = msg.with_user(user)
                self.assertEqual(msg_asuser._get_with_access('update'), msg_asuser if can_update else msg_asuser.browse())
                # sudo-ed messages (e.g. in controllers) are filtered the same way
                self.assertEqual(bool(msg_asuser.sudo()._get_with_access('update')), can_update)
                if msg_vals:
                    msg.write(original_vals)


@tagged('mail_message', 'security', 'post_install', '-at_install')
class TestMessageSubModelAccess(MessageAccessCommon):

    def test_ir_attachment_read_message_notification(self):
        message = self.record_admin.message_ids[0]
        attachment = self.env['ir.attachment'].create({
            'raw': b'My attachment',
            'name': 'doc.txt',
            'res_model': message._name,
            'res_id': message.id})
        # attach the attachment to the message
        message.write({'attachment_ids': [(4, attachment.id)]})
        message.write({'partner_ids': [(4, self.user_employee.partner_id.id)]})
        message.with_user(self.user_employee).read()
        # Test: Employee has access to attachment, ok because they can read message
        attachment.with_user(self.user_employee).fetch(['name', 'raw'])

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_mail_follower(self):
        """ Read access check on sub entities of mail.message """
        internal_record = self.record_internal.with_user(self.user_employee)
        internal_record.message_subscribe(
            partner_ids=self.user_portal.partner_id.ids
        )

        # employee can access
        follower = internal_record.message_follower_ids.filtered(
            lambda f: f.partner_id == self.user_portal.partner_id
        )
        self.assertTrue(follower)
        with self.assertRaises(AccessError):
            follower.with_user(self.user_portal).fetch(['partner_id'])

        # employee cannot update
        with self.assertRaises(AccessError):
            follower.write({'partner_id': self.user_admin.partner_id.id})
        follower.with_user(self.user_admin).write({'partner_id': self.user_admin.partner_id.id})

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_mail_notification(self):
        """ Limit update of notifications for internal users """
        internal_record = self.record_internal.with_user(self.user_admin)
        message = internal_record.message_post(
            body='Hello People',
            message_type='comment',
            partner_ids=(self.user_portal.partner_id + self.user_employee.partner_id).ids,
            subtype_id=self.env.ref('mail.mt_comment').id,
        )
        notifications = message.with_user(self.user_employee).notification_ids
        self.assertEqual(len(notifications), 2)
        self.assertTrue(bool(notifications.read(['read_date'])), 'Internal can read')

        notif_other = notifications.filtered(lambda n: n.res_partner_id == self.user_portal.partner_id)
        with self.assertRaises(AccessError):
            notif_other.write({'read_date': self.env.cr.now()})

        notif_own = notifications.filtered(lambda n: n.res_partner_id == self.user_employee.partner_id)
        notif_own.write({'read_date': self.env.cr.now()})
        # with self.assertRaises(AccessError):
        #     notif_own.write({'author_id': self.user_portal.partner_id.id})
        with self.assertRaises(AccessError):
            notif_own.write({'mail_message_id': self.record_internal.message_ids[0]})
        with self.assertRaises(AccessError):
            notif_own.write({'res_partner_id': self.user_admin.partner_id.id})

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_mail_notification_portal(self):
        """ In any case, portal should not modify notifications """
        with self.assertRaises(AccessError):
            self.assertFalse(self.env['mail.notification'].with_user(self.user_portal).check_access('write'))
        portal_record = self.record_portal.with_user(self.user_portal)
        message = portal_record.message_post(
            body='Hello People',
            message_type='comment',
            partner_ids=(self.user_portal_2.partner_id + self.user_employee.partner_id).ids,
            subtype_id=self.env.ref('mail.mt_comment').id,
        )
        notifications = message.notification_ids
        self.assertEqual(len(notifications), 2)
        self.assertTrue(bool(notifications.read(['read_date'])), 'Portal can read')
        self.assertEqual(notifications.res_partner_id, self.user_portal_2.partner_id + self.user_employee.partner_id)

        internal_record = self.record_internal.with_user(self.user_admin)
        message = internal_record.message_post(
            body='Hello People',
            message_type='comment',
            partner_ids=self.user_employee.partner_id.ids,
            subtype_id=self.env.ref('mail.mt_comment').id,
        )
        notifications = message.notification_ids.with_user(self.user_portal)
        with self.assertRaises(
            AccessError,
            msg="Portal cannot read notifications unless they are the recipient or the author"
        ):
            notifications.fetch(['read_date'])

    def test_many2one_convert_to_read(self):
        test_partner = self.env['res.partner'].create({
            'name': 'Test Customer',
        })

        self.record_portal.customer_id = test_partner
        customer = test_partner.with_user(self.user_portal)
        with self.assertRaises(AccessError):
            customer.read(['display_name'])
        carrier = self.record_portal.with_user(self.user_portal)

        res = carrier.read(['customer_id'])
        self.assertEqual(res[0]['customer_id'], (customer.id, 'Restricted record'))

        self.record_internal.customer_id = test_partner
        customer = test_partner.with_user(self.user_employee)
        customer.read(['display_name'])
        carrier = self.record_internal.with_user(self.user_employee)

        res = carrier.read(['customer_id'])
        self.assertEqual(res[0]['customer_id'], (customer.id, 'Test Customer'))

    def test_many2many_convert_to_read(self):
        test_partner = self.env['res.partner'].create({
            'name': 'Test Customer',
        })

        self.record_portal.related_partner_ids = test_partner
        customer = test_partner.with_user(self.user_portal)
        with self.assertRaises(AccessError):
            customer.read(['display_name'])
        carrier = self.record_portal.with_user(self.user_portal)

        res = carrier.read(['related_partner_ids'])
        self.assertEqual(res[0]['related_partner_ids'], [])

        self.record_internal.related_partner_ids = test_partner
        customer = test_partner.with_user(self.user_employee)
        customer.read(['display_name'])
        carrier = self.record_internal.with_user(self.user_employee)

        res = carrier.read(['related_partner_ids'])
        self.assertEqual(res[0]['related_partner_ids'], [customer.id])

    def test_many2one_web_read(self):
        test_partner = self.env['res.partner'].create({
            'name': 'Test Customer',
        })

        self.record_portal.customer_id = test_partner
        customer = test_partner.with_user(self.user_portal)
        with self.assertRaises(AccessError):
            customer.read(['display_name'])
        carrier = self.record_portal.with_user(self.user_portal)

        read_spec = {
            'customer_id': {
                'fields': {
                    'display_name': {},
                },
            },
        }
        res = carrier.web_read(read_spec)
        self.assertEqual(res[0]['customer_id']['display_name'], 'Restricted record')

        self.record_internal.customer_id = test_partner
        customer = test_partner.with_user(self.user_employee)
        customer.read(['display_name'])
        carrier = self.record_internal.with_user(self.user_employee)

        res = carrier.web_read(read_spec)
        self.assertEqual(res[0]['customer_id']['display_name'], 'Test Customer')
