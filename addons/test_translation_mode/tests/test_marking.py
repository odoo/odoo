"""What the server marks in translate mode.
It marks the texts it translates, as read by any code, in views, menus, reports,
errors and pages."""
from odoo.exceptions import UserError
from odoo.http import dispatcher
from odoo.http.session import session_store
from odoo.tests import JsonRpcException, new_test_user, tagged

from .common import (
    TranslateModeCase,
    TranslateModeHttpCase,
    extract_term_ids,
    in_translate_mode_request,
    require_module,
)
from odoo.addons.test_translation_mode.tools.markers import (
    has_marker,
    make_term_id,
    strip_markers,
)
from odoo.addons.test_translation_mode.tools.mode import (
    MARKING_CONTEXT_KEY,
    without_markers,
)


@tagged('post_install', '-at_install')
class TestMarking(TranslateModeCase):

    def test_web_read(self):
        belgium = self.env_fr.ref('base.be')
        [values] = belgium.web_read({'name': {}, 'display_name': {}})
        self.assertNoMarker(values)

        # A request is either in translate mode or not.
        # Its computed values (the display name) are never cached in the other mode.
        self.env.invalidate_all()
        partner = self.env_fr['res.partner'].create({'name': 'Test', 'country_id': belgium.id})
        with in_translate_mode_request():
            # First as a many2one value, so its display name isn't in the cache yet.
            [partner_values] = partner.web_read({'country_id': {'fields': {'display_name': {}}}})
            [values] = belgium.web_read({'name': {}, 'display_name': {}})
        self.assertMarked(partner_values['country_id']['display_name'], 'base', 'Belgium')
        self.assertMarked(values['name'], 'base', 'Belgium')
        self.assertMarked(values['display_name'], 'base', 'Belgium')
        self.assertEqual(strip_markers(values['name']), belgium.name)

    def test_get_views(self):
        Partner = self.env_fr['res.partner']
        with in_translate_mode_request():
            result = Partner.get_views([(False, 'form')])
        arch = result['views']['form']['arch']
        self.assertTrue(has_marker(arch))
        # Every term is marked with its en_US source and the module of its view.
        view = self.env['ir.ui.view'].browse(result['views']['form']['id'])
        views = view | self.env['ir.ui.view'].search([('inherit_id', 'child_of', view.id)])
        arch_field = self.env['ir.ui.view']._fields['arch_db']
        expected_ids = {
            make_term_id(v.xml_id.split('.')[0], term)
            for v in views.with_context(lang='en_US') if v.xml_id
            for term in arch_field.get_trans_terms(v.arch_db)
        }
        marked_ids = set(extract_term_ids(arch))
        self.assertTrue(marked_ids)
        self.assertLessEqual(marked_ids, expected_ids, "terms must be marked with their en_US source")
        # The label is marked with a module defining the field (e.g. mail redefines it).
        # The label is exported in the .pot of each of them.
        name_field = Partner._fields['name']
        self.assertIn(name_field._module, name_field._modules)
        self.assertMarked(result['models']['res.partner']['fields']['name']['string'], name_field._module, name_field.string)

        # The views cached in translate mode are not served outside of it.
        result = Partner.get_views([(False, 'form')])
        self.assertNoMarker(result['views']['form']['arch'])
        self.assertNoMarker(result['models']['res.partner']['fields']['name']['string'])

    def test_selection_labels(self):
        """The labels of the values added to a selection by another module are marked
        with that module, because they are in its .pot file."""
        require_module(self, 'mail')
        Action = self.env_fr['ir.actions.server'].with_context({MARKING_CONTEXT_KEY: True})
        labels = dict(Action.fields_get(['state'])['state']['selection'])
        sources = dict(Action._fields['state'].selection)
        self.assertMarked(labels['mail_post'], 'mail', sources['mail_post'])
        # This value is kept by mail without a label of its own, so its label is still base's.
        self.assertMarked(labels['code'], 'base', sources['code'])

    def test_action_help(self):
        action = self.env_fr.ref('base.action_partner_category_form')
        self.assertNoMarker(action._get_action_dict()['help'])
        with in_translate_mode_request():
            result = action._get_action_dict()
        self.assertMarked(result['name'], 'base', action.with_context(lang='en_US').name)
        help_field = action._fields['help']
        expected_ids = {
            make_term_id('base', term)
            for term in help_field.get_trans_terms(action.with_context(lang='en_US').help)
        }
        self.assertTrue(expected_ids)
        self.assertEqual(set(extract_term_ids(result['help'])), expected_ids)

    def test_code_translations(self):
        with in_translate_mode_request():
            value = self.env_fr._("Some %s text", "formatted")
        self.assertMarked(value, 'test_translation_mode', "Some %s text")
        self.assertTrue(value.endswith("Some formatted text"))
        self.assertNoMarker(self.env_fr._("Some %s text", "formatted"))

    def test_reports(self):
        """The HTML version of reports is marked in translate mode.
        PDF documents never are (downloads, emails, attachments)."""
        report = self.env.ref('base.ir_module_reference_print')
        module = self.env.ref('base.module_base')
        Report = self.env_fr['ir.actions.report']
        title = make_term_id('base', 'Introspection report on objects')
        with in_translate_mode_request():
            html, _type = Report._render_qweb_html(report.report_name, module.ids)
            # In tests, PDF reports are rendered as HTML (no wkhtmltopdf).
            pdf, _type = Report._render_qweb_pdf(report.report_name, module.ids)
            # This method is also called directly, e.g. by l10n_ar_stock.
            pre_rendered, _type = Report._pre_render_qweb_pdf(report.report_name, module.ids)
            # The HTML of a PDF document, rendered directly, e.g. by Studio's report editor.
            pdf_html, _type = Report._render_qweb_html(report.report_name, module.ids, data={'report_type': 'pdf'})
        # Reports are rendered as bytes.
        self.assertIn(title, extract_term_ids(html.decode()))
        self.assertNoMarker(pdf.decode())
        self.assertNoMarker(pre_rendered.decode())
        self.assertNoMarker(pdf_html.decode())
        self.assertNoMarker(Report._render_qweb_html(report.report_name, module.ids)[0].decode())
        # Not even with the marking context key, which the views, templates and field descriptions are cached under.
        # Any caller can send it in its context.
        with in_translate_mode_request():
            marked_context_pdf, _type = Report.with_context(**{MARKING_CONTEXT_KEY: True})._render_qweb_pdf(
                report.report_name, module.ids,
            )
        self.assertNoMarker(marked_context_pdf.decode())

    def test_report_file_name(self):
        """The file name of reports, shown with their HTML version,
        is marked with the term it is translated from.
        That term is the expression of the report's print_report_name."""
        report = self.env.ref('base.ir_module_reference_print')
        expression = "'Guide - %s' % object.name"
        report.print_report_name = expression
        module = self.env.ref('base.module_base')
        Report = self.env['ir.actions.report']
        self.assertEqual(Report.get_translate_mode_file_name(report.report_name, module.ids), 'Guide - base.pdf')
        with in_translate_mode_request():
            file_name = Report.get_translate_mode_file_name(report.report_name, module.ids)
        self.assertEqual(strip_markers(file_name), 'Guide - base.pdf')
        self.assertMarked(file_name, 'base', expression)
        self.assertFalse(Report.get_translate_mode_file_name(report.report_name, [1, 2]))

    def test_load_menus(self):
        """Menus are marked in translate mode, but never in the cached menus
        (load_menus), served to every user. This holds whatever the debug mode,
        even when they are computed during a request in translate mode."""
        Menu = self.env_fr['ir.ui.menu']
        menu = self.env.ref('base.menu_administration')
        self.env.registry.clear_cache()
        with in_translate_mode_request():
            marked = Menu.load_menus('translate')
            Menu.load_menus('1')
        self.assertMarked(marked[menu.id]['name'], 'base', menu.with_context(lang='en_US').name)
        for debug in ('translate', '1'):
            self.assertNoMarker(Menu.load_menus(debug)[menu.id]['name'])

    def test_orm_reads(self):
        """Any code reading translated values gets them marked,
        e.g. reports building their data in Python."""
        belgium = self.env_fr.ref('base.be')
        self.assertNoMarker(belgium.name)
        with in_translate_mode_request():
            belgium.invalidate_recordset()
            self.assertMarked(belgium.name, 'base', 'Belgium')
            # Related fields are marked with the record holding the value, e.g. the name of a cron,
            # inherited from its server action. Even when computed without markers (in a cached computation),
            # whereas reading the server action would mark it otherwise.
            cron = self.env_fr.ref('base.autovacuum_job')
            self.assertEqual(cron._fields['name'].related, 'ir_actions_server_id.name')
            with without_markers():
                cron.name
            self.assertMarked(cron.name, 'base', 'Base: Auto-vacuum internal data')
            # Records without xmlid are user data, which is not on Weblate.
            country = self.env_fr['res.country'].create({'name': 'Utopia', 'code': 'U1'})
            self.assertNoMarker(country.name)
            # Copies of records of modules (without xmlid) are recognized by the term of the same
            # model and field, e.g. the menus of each website.
            copy = belgium.copy({'code': 'B2', 'name': 'Belgium'}).with_context(lang='fr_FR')
            copy.invalidate_recordset()
            self.assertFalse(copy.get_external_id()[copy.id])
            self.assertMarked(copy.name, 'base', 'Belgium')
            # Customer data with an xmlid (exported or imported records) is not on Weblate either.
            exported = self.env_fr['res.country'].create({'name': 'Exportland', 'code': 'X1'})
            self.env['ir.model.data'].create({
                'module': '__export__', 'name': 'res_country_x1', 'model': 'res.country', 'res_id': exported.id,
            })
            exported.invalidate_recordset()
            self.assertNoMarker(exported.name)

    def test_business_code_sees_plain_texts(self):
        """Code comparing translated texts behaves as outside of translate mode,
        e.g. ``if self.name == _('New')`` after storing ``_('New')``,
        or ``base_import`` matching column titles with field labels."""
        with in_translate_mode_request():
            new = self.env_fr._("Some %s text", "new")
            category = self.env_fr['res.partner.category'].create({'name': new})
            category.invalidate_recordset()
            self.assertNoMarker(category.name)
            self.assertEqual(category.name, self.env_fr._("Some %s text", "new"))
            self.assertIn(category.name, {self.env_fr._("Some %s text", "new")})
            label = self.env_fr['res.partner'].fields_get(['name'])['name']['string']
            name_field = self.env['res.partner']._fields['name']
            self.assertMarked(label, name_field._module, name_field.string)
            self.assertEqual(label.lower(), self.env_fr['res.partner']._fields['name']._description_string(self.env_fr).lower())

    def test_error_messages(self):
        """The errors raised by the server are shown in dialogs.
        Their messages are marked like any text sent to the browser."""
        with in_translate_mode_request():
            with self.assertRaises(UserError) as error:
                self.env_fr['res.users'].browse(self.env.uid).active = False
        # As sent to the browser.
        message = dispatcher.serialize_exception(error.exception)['message']
        self.assertMarked(message, 'base', "You cannot deactivate the user you're currently logged in as.")


@tagged('post_install', '-at_install')
class TestMarkingPages(TranslateModeHttpCase):

    def test_pages_rendered_by_the_server(self):
        """The templates of pages rendered by the server are marked in translate mode only,
        and the marked templates are never served outside of it."""
        self.env.ref('base.module_web')._update_translations(['fr_FR'])
        login_term = make_term_id('web', 'Log in')

        # Logged out, in a session left in translate mode by a translator.
        self.authenticate(None, None, session_extra={'debug': 'translate'})
        page = self.url_open('/web/login?lang=fr_FR').text
        self.assertTrue(has_marker(page))
        self.assertIn(login_term, extract_term_ids(page))

        # Same page, without translate mode.
        self.url_open('/web/login?debug=0')
        page = self.url_open('/web/login?lang=fr_FR').text
        self.assertFalse(has_marker(page))

    def test_only_internal_users_turn_it_on(self):
        """Translate mode makes the server index the terms of the modules, from public routes.
        So only internal users turn it on. Their session keeps it once logged out, e.g. in the attendance kiosk."""

        def session_debug():
            return session_store().get(self.session.sid).debug

        def resolve():
            return self.make_jsonrpc_request('/test_translation_mode/resolve_terms', {'lang': 'en_US', 'term_ids': []})

        self.authenticate('admin', 'admin')
        self.url_open('/web/login?debug=translate')
        self.assertEqual(session_debug(), 'translate')
        self.assertEqual(resolve(), {})
        self.url_open('/web/session/logout', data={'csrf_token': self.csrf_token()}, allow_redirects=False)
        self.assertEqual(resolve(), {}, "the session keeps translate mode once logged out")

        # A visitor who isn't logged in can't turn it on. The other debug modes asked for are kept.
        self.authenticate(None, None)
        self.url_open('/web/login?debug=assets,translate')
        self.assertEqual(session_debug(), 'assets')
        with self.assertRaisesRegex(JsonRpcException, 'NotFound'):
            resolve()
        # Nor can a portal user.
        portal = new_test_user(self.env, login='test_translation_mode_portal', groups='base.group_portal')
        self.authenticate(portal.login, portal.login)
        self.url_open('/web/login?debug=translate')
        self.assertEqual(session_debug(), '')
