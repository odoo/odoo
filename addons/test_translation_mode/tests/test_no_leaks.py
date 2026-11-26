"""Markers never leave translate mode. They are never stored, sent to other sessions,
put in files or exports, nor seen by other databases."""
import io
import json
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from odoo.http import Response
from odoo.tests import tagged

from .common import (
    TranslateModeCase,
    TranslateModeHttpCase,
    in_translate_mode_request,
    require_module,
)
from odoo.addons.test_translation_mode.models.ir_http import _strip_file_response
from odoo.addons.test_translation_mode.tools import markers
from odoo.addons.test_translation_mode.tools.markers import (
    get_marked_terms,
    has_marker,
    make_term_id,
    mark,
    strip_markers,
)
from odoo.addons.test_translation_mode.tools.mode import (
    MARKING_CONTEXT_KEY,
    MODULE_NAME,
)


@tagged('post_install', '-at_install')
class TestNoLeaks(TranslateModeCase):

    def test_other_databases_are_untouched(self):
        """The patches apply to the whole server, but only the databases
        where the module is installed see a change. Here, one where it isn't."""
        partner = self.env['res.partner'].create({'name': 'Test'})
        marked = mark('base', 'Belgium', 'Belgique')
        Partner = self.env['res.partner'].with_context({MARKING_CONTEXT_KEY: True})
        not_installed = self.env.registry._init_modules - {MODULE_NAME}
        with patch.object(self.env.registry, '_init_modules', not_installed):
            partner.name = marked
            partner.flush_recordset()
            label = Partner.fields_get(['name'])['name']['string']
        self.env.cr.execute("SELECT name FROM res_partner WHERE id = %s", [partner.id])
        # Not assertEqual, because a marked text compares as the text without its markers.
        self.assertTrue(has_marker(self.env.cr.fetchone()[0]), "values are stored as given")
        self.assertNoMarker(label)

    def test_marked_terms_are_per_database(self):
        """The terms marked for a database are never resolved by another one."""
        Resolver = self.env['test_translation_mode.resolver']
        source = "A term marked in no .pot file"
        term_id = make_term_id('web', source)
        other_registry = SimpleNamespace()
        with patch(f'{markers.__name__}.request', SimpleNamespace(registry=other_registry)):
            mark('web', source, source)
        self.assertEqual(get_marked_terms(other_registry), {term_id: ('web', source)})
        self.assertEqual(Resolver._resolve_terms([term_id])[term_id]['state'], 'ignored')
        # A term marked for this database is known here.
        with (
            patch.dict(get_marked_terms(self.env.registry)),
            patch(f'{markers.__name__}.request', SimpleNamespace(registry=self.env.registry)),
        ):
            mark('web', source, source)
            self.assertEqual(Resolver._resolve_terms([term_id])[term_id]['state'], 'unknown')

    def test_stored_values_never_keep_markers(self):
        """Stored values never keep markers, whatever the way a marked value is stored.
        It can be assigned (as a compute would do), written or created."""
        assigned, written = self.env['res.partner'].create([{'name': 'Test'}, {'name': 'Test'}])
        with in_translate_mode_request():
            assigned.name = mark('base', 'Belgium', 'Belgique')
            self.assertEqual(assigned.name, 'Belgique')
            assigned.flush_recordset()
            written.write({'name': mark('base', 'Belgium', 'Belgique')})
            created = self.env['res.partner'].create({'name': mark('base', 'Belgium', 'Belgium')})
        self.env.cr.execute("SELECT name FROM res_partner WHERE id = %s", [assigned.id])
        self.assertEqual(self.env.cr.fetchone()[0], 'Belgique')
        self.assertEqual(written.name, 'Belgique')
        self.assertEqual(created.name, 'Belgium')
        # Markers escaped in JSON, e.g. the commands of a spreadsheet.
        param = self.env['ir.config_parameter'].create({
            'key': 'test_translation_mode.test', 'value': json.dumps({'name': mark('base', 'Belgium', 'Belgique')}),
        })
        param.flush_recordset()
        self.env.cr.execute("SELECT value FROM ir_config_parameter WHERE id = %s", [param.id])
        self.assertEqual(self.env.cr.fetchone()[0], '{"name": "Belgique"}')

    def test_json_fields_never_keep_markers(self):
        """The fields holding JSON never keep markers.
        These are the Json, Properties and PropertiesDefinition fields."""
        require_module(self, 'mail')
        belgium = mark('base', 'Belgium', 'Belgique')
        ScheduledMessage = self.env['mail.scheduled.message']  # noqa: OLS03001
        field = ScheduledMessage._fields['send_context']
        self.assertNoMarker(field.convert_to_cache({'subject': [belgium]}, ScheduledMessage))
        # Escaped in a string holding JSON, as in spreadsheet commands.
        value = field.convert_to_cache({'commands': json.dumps([belgium])}, ScheduledMessage)
        self.assertNoMarker(value['commands'])
        # Properties, e.g. with a text pasted from a tab not in translate mode.
        partner = self.env['res.partner'].create({'name': 'Test'})
        definition = partner.properties_base_definition_id
        definition.properties_definition = [{'name': 'country', 'type': 'char', 'string': belgium}]
        partner.properties = {'country': belgium}
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertNoMarker(definition.properties_definition)
        self.assertNoMarker(partner.read(['properties'])[0]['properties'])

    def test_translation_updates_strip_markers(self):
        # E.g. the translations dialog of a field, opened in translate mode.
        country = self.env['res.country'].create({'name': 'Probeland', 'code': 'QZ'})
        with in_translate_mode_request():
            country.update_field_translations('name', {'fr_FR': mark('base', 'Probeland', 'Probeland FR')})
        self.env.cr.execute("SELECT name->>'fr_FR' FROM res_country WHERE id = %s", [country.id])
        self.assertEqual(self.env.cr.fetchone()[0], 'Probeland FR')
        # Translations of html fields are by source term, so the keys are stripped too.
        self.assertEqual(
            strip_markers({'fr_FR': {mark('base', 'Hello', 'Hello'): mark('base', 'Hello', 'Bonjour')}}),
            {'fr_FR': {'Hello': 'Bonjour'}},
        )

    def test_attachments_strip_markers(self):
        marked = mark('base', 'Belgium', 'Belgique').encode()
        Attachment = self.env['ir.attachment']
        text = Attachment.create({'name': 'probe.xml', 'raw': b'<p>' + marked + b'</p>'})
        self.assertEqual(text.raw.content, b'<p>Belgique</p>')
        # Binary files are never changed, whatever bytes they hold.
        binary = Attachment.create({'name': 'probe.bin', 'raw': b'\x00\xff' + marked, 'mimetype': 'application/octet-stream'})
        self.assertEqual(binary.raw.content, b'\x00\xff' + marked)
        # Markers escaped in JSON, e.g. the snapshot of a spreadsheet.
        escaped = json.dumps({'name': mark('base', 'Belgium', 'Belgique')}).encode()
        snapshot = Attachment.create({'name': 'probe.json', 'raw': escaped, 'mimetype': 'application/json'})
        self.assertEqual(snapshot.raw.content, b'{"name": "Belgique"}')
        # Office documents built in translate mode are zipped XML files.
        # Their other files are left as they are.
        image = b'\x89PNG' + marked
        office = io.BytesIO()
        with zipfile.ZipFile(office, 'w', compression=zipfile.ZIP_DEFLATED) as files:
            files.writestr('xl/sharedStrings.xml', b'<t>' + marked + b'</t>')
            files.writestr('xl/media/image.png', image)
        mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        with in_translate_mode_request():
            xlsx = Attachment.create({'name': 'probe.xlsx', 'raw': office.getvalue(), 'mimetype': mimetype})
        with zipfile.ZipFile(io.BytesIO(xlsx.raw.content)) as files:
            self.assertEqual(files.read('xl/sharedStrings.xml'), b'<t>Belgique</t>')
            self.assertEqual(files.read('xl/media/image.png'), image)
        # Zip files that can't be read (here with an encrypted entry) are kept as they are.
        encrypted = bytearray(office.getvalue())
        encrypted[6] |= 1  # The encryption flag of the first entry, in its local header and in the central directory.
        encrypted[encrypted.find(b'PK\x01\x02') + 8] |= 1
        with in_translate_mode_request():
            kept = Attachment.create({'name': 'probe.zip', 'raw': bytes(encrypted), 'mimetype': 'application/zip'})
        self.assertEqual(kept.raw.content, bytes(encrypted))

    def test_downloaded_files_strip_markers(self):
        """Files built on the fly in translate mode are sent without markers, whatever their route.
        For example, an .ics file holding the name of a translated alarm."""
        marked = mark('calendar', '15 Minutes', '15 minutes').encode()

        def response(data, disposition, mimetype):
            return Response(data, headers={'Content-Disposition': disposition}, mimetype=mimetype)

        ics = response(b'DESCRIPTION:' + marked, 'attachment; filename=invitation.ics', 'text/calendar')
        _strip_file_response(ics)
        self.assertEqual(ics.get_data(), b'DESCRIPTION:15 minutes')
        self.assertEqual(ics.content_length, len(b'DESCRIPTION:15 minutes'))
        # Zip files, e.g. Office documents.
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as files:
            files.writestr('event.ics', b'DESCRIPTION:' + marked)
        zipped = response(archive.getvalue(), 'attachment; filename=events.zip', 'application/zip')
        _strip_file_response(zipped)
        with zipfile.ZipFile(io.BytesIO(zipped.get_data())) as files:
            self.assertEqual(files.read('event.ics'), b'DESCRIPTION:15 minutes')
        # Pages, and files shown in the browser, are marked like the rest of translate mode.
        inline = response(b'DESCRIPTION:' + marked, 'inline; filename=invitation.ics', 'text/calendar')
        _strip_file_response(inline)
        self.assertEqual(inline.get_data(), b'DESCRIPTION:' + marked)

    def test_bus_notifications(self):
        """Notifications never carry markers. They reach every session of their channel,
        including those not in translate mode (the user's other devices,
        other people sharing the account)."""
        require_module(self, 'bus')
        Bus = self.env['bus.bus']  # noqa: OLS03001
        # Outside of translate mode too, e.g. for a text posted by a tab opened before
        # the session switched to translate mode.
        self.env.user._bus_send('test/plain', {'name': mark('base', 'Belgium', 'Belgique')})  # noqa: OLS03028
        self.env.cr.precommit.run()
        [bus] = Bus.search([('message', 'like', '"type":"test/plain"')])
        self.assertEqual(json.loads(bus.message)['payload'], {'name': 'Belgique'})


@tagged('post_install', '-at_install')
class TestNoLeaksInFiles(TranslateModeHttpCase):

    def test_report_download(self):
        """Documents downloaded in translate mode are never marked.
        For example, the file name of reports is a Python expression stored in a translated field,
        evaluated for the download."""
        report = self.env.ref('base.ir_module_reference_print')
        report.print_report_name = "'Guide - %s' % object.name"
        module = self.env.ref('base.module_base')
        self.authenticate('admin', 'admin')
        self.url_open('/odoo?debug=translate')
        url = f'/report/pdf/{report.report_name}/{module.id}'
        response = self.url_open('/report/download', data={
            'data': json.dumps([url, 'qweb-pdf']),
            'context': json.dumps({}),
            'csrf_token': self.csrf_token(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('Guide%20-%20base.pdf', response.headers['Content-Disposition'])
        self.assertNoMarker(response.text)

    def test_export(self):
        """Exported files are never marked. The values read for them aren't,
        and the markers of what the browser posts are removed.
        For example, column labels read from marked views are posted,
        even by a tab that isn't in translate mode itself."""
        self.authenticate('admin', 'admin')
        self.url_open('/odoo?debug=translate')
        partner = self.env.ref('base.partner_admin')
        partner.country_id = self.env.ref('base.be')
        country = partner.country_id.with_context(lang=self.env.ref('base.user_admin').lang).name
        label = mark('base', 'Country', 'Pays')
        params = {
            'model': 'res.partner',
            'fields': [
                {'name': 'name', 'label': 'Name'},
                {'name': 'country_id', 'label': label},
            ],
            'ids': [partner.id],
            'domain': [],
            'import_compat': False,
        }

        def post(route, data=None, files=None):
            response = self.url_open(route, data={**(data or {}), 'csrf_token': self.csrf_token()}, files=files)
            self.assertEqual(response.status_code, 200)
            return response.content

        def xlsx_text(content):
            with zipfile.ZipFile(io.BytesIO(content)) as xlsx:
                return ''.join(xlsx.read(name).decode() for name in xlsx.namelist() if name.endswith('.xml'))

        # The parameters are posted as the browser does,
        # and JSON.stringify doesn't escape the markers.
        data = {'data': json.dumps(params, ensure_ascii=False)}
        csv = post('/web/export/csv', data).decode()
        xlsx = xlsx_text(post('/web/export/xlsx', data))
        # The pivot table is posted as a JSON file, as the browser does.
        table = {
            'title': label, 'model': 'res.partner', 'measure_count': 1, 'origin_count': 1,
            'col_group_headers': [[{'title': label, 'width': 1, 'height': 1}]],
            'measure_headers': [], 'origin_headers': [], 'rows': [],
        }
        pivot = xlsx_text(post('/web/pivot/export_xlsx', files={
            'data': ('data.json', json.dumps(table, ensure_ascii=False), 'application/json'),
        }))
        for content in (csv, xlsx):
            # A translated value, which is marked outside of exports.
            self.assertIn(country, content)
        for content in (csv, xlsx, pivot):
            self.assertIn('Pays', content)
            self.assertNoMarker(content)
