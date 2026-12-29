# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging

from contextlib import contextmanager
from unittest.mock import patch, Mock

from odoo import Command, models
from odoo.tests.common import new_test_user, TransactionCase, HttpCase
from odoo.tools import reset_cached_properties
from odoo.tools.mail import email_split_and_format


_logger = logging.getLogger(__name__)


DISABLED_MAIL_CREATE_CONTEXT = {
    'mail_create_nolog': True,
    'mail_create_nosubscribe': True,
    'no_reset_password': True,
}


def reset_apikey(env):
    """ Remove the API key that authenticated the transaction of ``env``.

    The API key of a transaction cannot change, but the tests of a class share
    their transaction: checking a key in a test must be undone by hand.
    """
    transaction = env.transaction
    transaction.apikey = None
    for transaction_env in transaction.envs:
        reset_cached_properties(transaction_env)


class BaseCommon(TransactionCase):
    _test_user_groups = ('base.group_user',)

    _test_user_name = 'Test User'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Mail logic won't be tested by default in other modules.
        # Mail API overrides should be tested with dedicated tests on purpose
        # Hack to use with_context and avoid manual context dict modification
        cls.env = cls.env['base'].with_context(**cls.default_env_context()).env

        # setup_independent_user() must run before setup_independent_company():
        # some overrides (e.g. account) create the independent company using
        # cls.env, so cls.env must already point to the independent user by
        # then. Otherwise, the company ends up being assigned to the shared
        # superuser instead of the test user.
        independent_user = cls.setup_independent_user()
        if independent_user:
            cls.env = cls.env(user=independent_user)
            cls.user = cls.env.user
        else:
            cls.env.user.group_ids += cls.get_default_groups()
        company = cls.setup_independent_company()
        if company not in cls.env.company:
            cls.env.user.write({
                'company_id': company.id,
                'company_ids': [Command.set((company | company.child_ids).ids)]
            })
        if cls._test_user_groups:
            cls._test_user = new_test_user(
                cls.env,
                name=cls._test_user_name,
                login='test_user',
                password='test_user',
                email='test_user@test.com',
                # Resolve groups tolerantly: a class may list a group belonging to
                # a module that is not installed in the current run (cross-module
                # regressions, see the # FIXME notes on some _test_user_groups). Such a
                # group is simply ignored when its module is absent.
                group_ids=[
                    group.id
                    for xmlid in cls._test_user_groups
                    if (group := cls.env.ref(xmlid, raise_if_not_found=False))
                ],
                company_id=company.id,
                company_ids=[Command.set(company.ids)],
            )
        else:
            cls._test_user = cls.env.user

        # Make sure all class variables have the same env.
        # Do not specify any class variables before the env changes.
        cls.company = company
        cls.currency = company.currency_id

        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Partner',
        })

        cls.group_public = cls.quick_ref('base.group_public')
        cls.group_portal = cls.quick_ref('base.group_portal')
        cls.group_user = cls.quick_ref('base.group_user')
        cls.group_system = cls.quick_ref('base.group_system')

    def _callSetUp(self):
        super()._callSetUp()

        if not self._test_user_groups:
            return

        self.env = self.env(user=self._test_user.id)

        for key in dir(self):
            if key.startswith('__'):
                continue
            value = getattr(self, key)
            if isinstance(value, models.BaseModel):
                setattr(self, key, value.with_env(self.env))

        self.patch(self.env.transaction, "default_env", self.env)

        self.env.invalidate_all()

    @classmethod
    def default_env_context(cls):
        """ To Override to reactivate the tracking """
        return {**DISABLED_MAIL_CREATE_CONTEXT}

    @classmethod
    def setup_other_currency(cls, code, **kwargs):
        rates = kwargs.pop('rates', [])
        company_id = kwargs.pop('company_id', False)
        currency = cls._enable_currency(code)
        currency.rate_ids.unlink()
        currency.write({
            'active': True,
            'rate_ids': [Command.create(
                {
                    'name': rate_date,
                    'rate': rate,
                    'company_id': company_id or cls.env.company.id,
                }
            ) for rate_date, rate in rates],
            **kwargs,
        })
        return currency

    _test_independent_company_xmlid = None

    @classmethod
    def setup_independent_company(cls):
        if cls._test_independent_company_xmlid:
            return cls.env.ref(cls._test_independent_company_xmlid)
        cls.setup_main_company()
        return cls.env.company

    @classmethod
    def setup_main_company(cls, currency_code='USD'):
        cls._use_currency(cls.env.company, currency_code)

    @classmethod
    def setup_independent_user(cls):
        return None

    @classmethod
    def get_default_groups(cls):
        return cls.env.ref('base.group_user')

    @classmethod
    def _enable_currency(cls, currency_code):
        currency = cls.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', currency_code.upper())],
            limit=1,
        )
        currency.action_unarchive()
        return currency

    @classmethod
    def _use_currency(cls, company, currency_code):
        # Enforce constant currency
        currency = cls._enable_currency(currency_code)
        if company.currency_id != currency:
            company.__class__.currency_id._update_cache(cls.env.company, currency.id, dirty=True)
            # this is equivalent to cls.env.company.currency_id = currency but without triggering buisness code checks.
            # The value is added in cache, and the cache value is set as dirty so that that
            # the value will be written to the database on next flush.
            # this was needed because some journal entries may exist when running tests, especially l10n demo data.

    @classmethod
    def _create_partner(cls, **create_values):
        return cls.env['res.partner'].create({
            'name': "Test Partner",
            'company_id': False,
            **create_values,
        })

    _force_new_company = False

    @classmethod
    def _create_company(cls, company_xmlid=None, candidate_xmlids=None, name="Secondary Test Company", **create_values):
        if company_xmlid:
            template_company = cls.env.ref(company_xmlid)
        else:
            if candidate_xmlids is None:
                candidate_xmlids = ('base.test_company', 'base.test_company_with_branch', 'base.test_company_template', 'base.test_company_template2')
            for xmlid in candidate_xmlids:
                template_company = cls.env.ref(xmlid)
                if template_company not in cls.env.user.company_ids:
                    company_xmlid = xmlid
                    break
        force_create = cls._force_new_company or 'parent_id' in create_values
        create_values['name'] = name
        if force_create or template_company in cls.env.user.company_ids:
            if not force_create:
                _logger.info("Cannot use %s, already in the companies of user %s", company_xmlid or "any template company", cls.env.user.name)
            company = cls.env['res.company'].create(create_values)
        else:
            if company_xmlid:
                _logger.info('Using %s to create company %s', company_xmlid, name)
            template_company.write(create_values)
            company = template_company
        cls.env.user.company_ids = [Command.link(company.id)]
        return company

    @classmethod
    def _create_new_internal_user(cls, **kwargs):
        return new_test_user(
            cls.env,
            **({'login': 'internal_user'} | kwargs),
        )

    @classmethod
    def _create_new_portal_user(cls, **kwargs):
        return new_test_user(
            cls.env,
            groups='base.group_portal',
            **({'login': 'portal_user'} | kwargs),
        )

    @classmethod
    def quick_ref(cls, xmlid):
        """Find the matching record, without an existence check."""
        model, id = cls.env['ir.model.data']._xmlid_to_res_model_res_id(xmlid)
        return cls.env[model].browse(id)


class TransactionCaseWithUserDemo(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.ref('base.partner_admin').write({'name': 'Mitchell Admin'})
        cls.user_demo = cls.env['res.users'].search([('login', '=', 'demo')])
        cls.partner_demo = cls.user_demo.partner_id

        if not cls.user_demo:
            cls.env['ir.config_parameter'].sudo().set_int('auth_password_policy.minlength', 4)
            cls.partner_demo = cls.env['res.partner'].create({
                'name': 'Marc Demo',
                'email': 'mark.brown23@example.com',
            })
            cls.user_demo = cls.env['res.users'].create({
                'login': 'demo',
                'password': 'demo',
                'partner_id': cls.partner_demo.id,
                'group_ids': [Command.set([cls.env.ref('base.group_user').id, cls.env.ref('base.group_partner_manager').id])],
            })


class HttpCaseWithUserDemo(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_admin = cls.env.ref('base.user_admin')
        cls.user_admin.write({'name': 'Mitchell Admin'})
        cls.partner_admin = cls.user_admin.partner_id
        cls.user_demo = cls.env['res.users'].search([('login', '=', 'demo')])
        cls.partner_demo = cls.user_demo.partner_id

        if not cls.user_demo:
            cls.env['ir.config_parameter'].sudo().set_int('auth_password_policy.minlength', 4)
            cls.partner_demo = cls.env['res.partner'].create({
                'name': 'Marc Demo',
                'email': 'mark.brown23@example.com',
                'tz': 'UTC'
            })
            cls.user_demo = cls.env['res.users'].create({
                'login': 'demo',
                'password': 'demo',
                'partner_id': cls.partner_demo.id,
                'group_ids': [Command.set([cls.env.ref('base.group_user').id, cls.env.ref('base.group_partner_manager').id])],
            })


class SavepointCaseWithUserDemo(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.user_demo = cls.env['res.users'].search([('login', '=', 'demo')])
        cls.partner_demo = cls.user_demo.partner_id

        if not cls.user_demo:
            cls.env['ir.config_parameter'].sudo().set_int('auth_password_policy.minlength', 4)
            cls.partner_demo = cls.env['res.partner'].create({
                'name': 'Marc Demo',
                'email': 'mark.brown23@example.com',
            })
            cls.user_demo = cls.env['res.users'].create({
                'login': 'demo',
                'password': 'demo',
                'partner_id': cls.partner_demo.id,
                'group_ids': [Command.set([cls.env.ref('base.group_user').id, cls.env.ref('base.group_partner_manager').id])],
            })

    @classmethod
    def _load_partners_set(cls):
        cls.partner_category = cls.env['res.partner.category'].create({
            'name': 'Sellers',
            'color': 2,
        })
        cls.partner_category_child_1 = cls.env['res.partner.category'].create({
            'name': 'Office Supplies',
            'parent_id': cls.partner_category.id,
        })
        cls.partner_category_child_2 = cls.env['res.partner.category'].create({
            'name': 'Desk Manufacturers',
            'parent_id': cls.partner_category.id,
        })

        # Load all the demo partners
        cls.partners = cls.env['res.partner'].create([
            {
                'name': 'Inner Works', # Wood Corner
                'state_id': cls.env.ref('base.state_us_1').id,
                'category_id': [Command.set([cls.partner_category_child_1.id, cls.partner_category_child_2.id,])],
                'child_ids': [Command.create({
                    'name': 'Sheila Ruiz', # 'Willie Burke',
                }), Command.create({
                    'name': 'Wyatt Howard', # 'Ron Gibson',
                }), Command.create({
                    'name': 'Austin Kennedy', # Tom Ruiz
                })],
            }, {
                'name': 'Pepper Street',  # 'Acme Corporation',
                'state_id': cls.env.ref('base.state_us_2').id,
                'child_ids': [Command.create({
                    'name': 'Liam King', # 'Douglas Fletcher',
                }), Command.create({
                    'name': 'Craig Richardson', # 'Floyd Steward',
                }), Command.create({
                    'name': 'Adam Cox', # 'Addison Olson',
                })],
            }, {
                'name': 'AnalytIQ', #'Gemini Furniture',
                'state_id': cls.env.ref('base.state_us_3').id,
                'child_ids': [Command.create({
                    'name': 'Pedro Boyd', # Edwin Hansen
                }), Command.create({
                    'name': 'Landon Roberts', # 'Jesse Brown',
                    'company_id': cls.env.ref('base.main_company').id,
                }), Command.create({
                    'name': 'Leona Shelton', # 'Soham Palmer',
                }), Command.create({
                    'name': 'Scott Kim', # 'Oscar Morgan',
                })],
            }, {
                'name': 'Urban Trends', # 'Ready Mat',
                'state_id': cls.env.ref('base.state_us_4').id,
                'category_id': [Command.set([cls.partner_category_child_1.id, cls.partner_category_child_2.id,])],
                'child_ids': [Command.create({
                    'name': 'Louella Jacobs', # 'Billy Fox',
                }), Command.create({
                    'name': 'Albert Alexander', # 'Kim Snyder',
                }), Command.create({
                    'name': 'Brad Castillo', # 'Edith Sanchez',
                }), Command.create({
                    'name': 'Sophie Montgomery', # 'Sandra Neal',
                }), Command.create({
                    'name': 'Chloe Bates', # 'Julie Richards',
                }), Command.create({
                    'name': 'Mason Crawford', # 'Travis Mendoza',
                }), Command.create({
                    'name': 'Elsie Kennedy', # 'Theodore Gardner',
                })],
            }, {
                'name': 'Ctrl-Alt-Fix', # 'The Jackson Group',
                'state_id': cls.env.ref('base.state_us_5').id,
                'child_ids': [Command.create({
                    'name': 'carole miller', # 'Toni Rhodes',
                }), Command.create({
                    'name': 'Cecil Holmes', # 'Gordon Owens',
                })],
            }, {
                'name': 'Ignitive Labs', # 'Azure Interior',
                'state_id': cls.env.ref('base.state_us_6').id,
                'child_ids': [Command.create({
                    'name': 'Jonathan Webb', # 'Brandon Freeman',
                }), Command.create({
                    'name': 'Clinton Clark', # 'Nicole Ford',
                }), Command.create({
                    'name': 'Howard Bryant', # 'Colleen Diaz',
                })],
            }, {
                'name': 'Amber & Forge', # 'Lumber Inc',
                'state_id': cls.env.ref('base.state_us_7').id,
                'child_ids': [Command.create({
                    'name': 'Mark Webb', # 'Lorraine Douglas',
                })],
            }, {
                'name': 'Rebecca Day', # 'Chester Reed',
                'parent_id': cls.env.ref('base.main_partner').id,
            }, {
                'name': 'Gabriella Jennings', # 'Dwayne Newman',
                'parent_id': cls.env.ref('base.main_partner').id,
            }
        ])


class TransactionCaseWithUserPortal(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls.env['res.users'].sudo().search([('login', '=', 'portal')])
        cls.partner_portal = cls.user_portal.partner_id

        if not cls.user_portal:
            cls.env['ir.config_parameter'].sudo().set_int('auth_password_policy.minlength', 4)
            cls.partner_portal = cls.env['res.partner'].create({
                'name': 'Joel Willis',
                'email': 'joel.willis63@example.com',
            })
            cls.user_portal = cls.env['res.users'].with_context(no_reset_password=True).create({
                'login': 'portal',
                'password': 'portal',
                'partner_id': cls.partner_portal.id,
                'group_ids': [Command.set([cls.env.ref('base.group_portal').id])],
            })


class HttpCaseWithUserPortal(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls.env['res.users'].sudo().search([('login', '=', 'portal')])
        cls.partner_portal = cls.user_portal.partner_id

        if not cls.user_portal:
            cls.env['ir.config_parameter'].sudo().set_int('auth_password_policy.minlength', 4)
            cls.partner_portal = cls.env['res.partner'].create({
                'name': 'Joel Willis',
                'email': 'joel.willis63@example.com',
            })
            cls.user_portal = cls.env['res.users'].with_context(no_reset_password=True).create({
                'login': 'portal',
                'password': 'portal',
                'partner_id': cls.partner_portal.id,
                'group_ids': [Command.set([cls.env.ref('base.group_portal').id])],
            })


class MockSmtplibCase:
    """Class which allows you to mock the smtplib feature, to be able to test in depth the
    sending of emails. Unlike "MockEmail" which mocks mainly the <ir.mail_server> methods,
    here we mainly mock the smtplib to be able to test the <ir.mail_server> model.
    """
    @contextmanager
    def mock_smtplib_connection(self):
        self.emails = []

        origin = self

        class TestingSMTPSession:
            """SMTP session object returned during the testing.

            So we do not connect to real SMTP server. Store the mail
            server id used for the SMTP connection and other information.

            Can be mocked for testing to know which with arguments the email was sent.
            """
            def quit(self):
                pass

            def send_message(self, message, smtp_from, smtp_to_list):
                origin.emails.append({
                    # message
                    'message': message.as_string(),
                    'msg_cc': message['Cc'],
                    'msg_from': message['From'],
                    'msg_from_fmt': email_split_and_format(message['From'])[0],
                    'msg_to': message['To'],
                    # smtp
                    'smtp_from': smtp_from,
                    'smtp_to_list': smtp_to_list,
                    'from_filter': self.from_filter,

                })

            def set_debuglevel(self, smtp_debug):
                pass

            def ehlo_or_helo_if_needed(self):
                pass

            def login(self, user, password):
                pass

            def starttls(self, keyfile=None, certfile=None, context=None):
                pass

        self.testing_smtp_session = TestingSMTPSession()

        IrMailServer = self.env['ir.mail_server']
        connect_origin = type(IrMailServer)._connect__
        find_mail_server_origin = type(IrMailServer)._find_mail_server

        # custom mock to avoid losing context
        def mock_function(func):
            mock = Mock()

            def _call(*args, **kwargs):
                mock(*args[1:], **kwargs)
                return func(*args, **kwargs)

            _call.mock = mock
            return _call

        with patch('smtplib.SMTP_SSL', side_effect=lambda *args, **kwargs: self.testing_smtp_session), \
             patch('smtplib.SMTP', side_effect=lambda *args, **kwargs: self.testing_smtp_session), \
             patch.object(type(IrMailServer), '_disable_send', lambda _: False), \
             patch.object(type(IrMailServer), '_connect__', mock_function(connect_origin)) as connect_mocked, \
             patch.object(type(IrMailServer), '_find_mail_server', mock_function(find_mail_server_origin)) as find_mail_server_mocked:
            self.connect_mocked = connect_mocked.mock
            self.find_mail_server_mocked = find_mail_server_mocked.mock
            yield

    def _build_email(self, mail_from, return_path=None, **kwargs):
        headers = {'Return-Path': return_path} if return_path else {}
        headers.update(**kwargs.pop('headers', {}))
        return self.env['ir.mail_server']._build_email__(
            mail_from,
            kwargs.pop('email_to', 'dest@example-é.com'),
            kwargs.pop('subject', 'subject'),
            kwargs.pop('body', 'body'),
            headers=headers,
            **kwargs,
        )

    def _send_email(self, msg, smtp_session):
        IrMailServer = self.env['ir.mail_server']
        with patch.object(type(IrMailServer), '_disable_send', lambda _: False):
            IrMailServer.send_email(msg, smtp_session=smtp_session)
        return smtp_session.messages.pop()

    def assertSMTPEmailsSent(self, smtp_from=None, smtp_to_list=None,
                             message_from=None, msg_from=None,
                             mail_server=None, from_filter=None,
                             emails_count=1,
                             msg_cc_lst=None, msg_to_lst=None):
        """Check that the given email has been sent. If one of the parameter is
        None it is just ignored and not used to retrieve the email.

        :param smtp_from: FROM used for the authentication to the mail server
        :param smtp_to_list: List of destination email address
        :param message_from: FROM used in the SMTP headers
        :param mail_server: used to compare the 'from_filter' as an alternative
          to using the from_filter parameter
        :param from_filter: from_filter of the <ir.mail_server> used to send the
          email. False means 'match everything';'
        :param emails_count: the number of emails which should match the condition
        :param msg_cc_lst: optional check msg_cc value of email;
        :param msg_to_lst: optional check msg_to value of email;

        :return: True if at least one email has been found with those parameters
        """
        if from_filter is not None and mail_server:
            raise ValueError('Invalid usage: use either from_filter either mail_server')

        if from_filter is None and mail_server is not None:
            from_filter = mail_server.from_filter
        matching_emails = list(filter(
            lambda email:
                (smtp_from is None or smtp_from == email['smtp_from'])
                and (smtp_to_list is None or smtp_to_list == email['smtp_to_list'])
                and (message_from is None or 'From: %s' % message_from in email['message'])
                # might have header being name <email> instead of "name" <email>, to check
                and (msg_from is None or (msg_from == email['msg_from'] or msg_from == email['msg_from_fmt']))
                and (from_filter is None or from_filter == email['from_filter']),
            self.emails,
        ))

        debug_info = ''
        matching_emails_count = len(matching_emails)
        if matching_emails_count != emails_count:
            debug_info = '\n'.join(
                f"SMTP-From: {email['smtp_from']}, SMTP-To: {email['smtp_to_list']}, "
                f"Msg-From: {email['msg_from']}, Msg-To: {email['msg_to']}, From_filter: {email['from_filter']})"
                for email in self.emails
            )
        self.assertEqual(
            matching_emails_count, emails_count,
            msg=f'Incorrect emails sent: {matching_emails_count} found, {emails_count} expected'
                f'\nConditions\nSMTP-From: {smtp_from}, SMTP-To: {smtp_to_list}, Msg-From: {message_from or msg_from}, From_filter: {from_filter}'
                f'\nNot found in\n{debug_info}'
        )
        if msg_to_lst is not None:
            for email in matching_emails:
                self.assertListEqual(sorted(email_split_and_format(email['msg_to'])), sorted(msg_to_lst))
        if msg_cc_lst is not None:
            for email in matching_emails:
                self.assertListEqual(sorted(email_split_and_format(email['msg_cc'])), sorted(msg_cc_lst))

    @classmethod
    def _init_mail_gateway(cls):
        cls.default_from_filter = False
        cls.env['ir.config_parameter'].sudo().set_str('mail.default.from_filter', cls.default_from_filter)

    @classmethod
    def _init_mail_servers(cls):
        cls.env['ir.mail_server'].search([]).unlink()

        ir_mail_server_values = {
            'smtp_host': 'smtp_host',
            'smtp_encryption': 'none',
        }
        cls.mail_servers = cls.env['ir.mail_server'].create([
            {
                'name': 'Domain based server',
                'from_filter': 'test.mycompany.com',
                'sequence': 0,
                ** ir_mail_server_values,
            }, {
                'name': 'User specific server',
                'from_filter': 'specific_user@test.mycompany.com',
                'sequence': 1,
                ** ir_mail_server_values,
            }, {
                'name': 'Server Notifications',
                'from_filter': 'notifications.test@test.mycompany.com',
                'sequence': 2,
                ** ir_mail_server_values,
            }, {
                'name': 'Server No From Filter',
                'from_filter': False,
                'sequence': 3,
                ** ir_mail_server_values,
            },
        ])
        (
            cls.mail_server_domain, cls.mail_server_user,
            cls.mail_server_notification, cls.mail_server_default
        ) = cls.mail_servers
