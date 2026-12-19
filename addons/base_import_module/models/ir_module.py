import ast
import io
import json
import logging
import lxml
import os
import pathlib
import sys
import traceback
import zipfile
from babel.messages import extract
from collections import defaultdict
from io import BytesIO
from os.path import join as opj

from odoo import api, fields, models, _
from odoo.exceptions import AccessDenied, AccessError, UserError
from odoo.fields import Domain
from odoo.modules.module import MANIFEST_NAMES, Manifest
from odoo.release import major_version
from odoo.tools import BinaryBytes, SQL, convert_file
from odoo.tools import file_open, file_path, file_open_temporary_directory
from odoo.tools.misc import OrderedSet, topological_sort
from odoo.tools.translate import JAVASCRIPT_TRANSLATION_COMMENT, CodeTranslations, TranslationImporter, get_base_langs

from odoo.addons.base.models.ir_asset import is_wildcard_glob

_logger = logging.getLogger(__name__)

APPS_URL = "https://apps.odoo.com"
MAX_FILE_SIZE = 100 * 1024 * 1024  # in megabytes


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    is_industry = fields.Boolean(string="Odoo Industry module")
    module_type = fields.Selection([
        ('official', 'Official Apps'),
        ('industries', 'Industries'),
    ], compute='_compute_module_type', search='_search_module_type')
    total_lines_of_code = fields.Integer(
        string="Extra lines of Code",
        store=False,  # info is retrieved from the appstore in web_read
        help="Number of lines of code that may be billed under an Enterprise subscription."
            " For exact pricing details, please contact your account manager or visit odoo.com/pricing.",
    )

    @api.depends('is_industry')
    def _compute_module_type(self):
        for module in self:
            module.module_type = 'industries' if module.is_industry else 'official'

    def _search_module_type(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return [('is_industry', 'in', [v == 'industries' for v in value if v])]

    @api.model
    def _load_module_terms(self, modules, langs, overwrite=False):
        super()._load_module_terms(modules, langs, overwrite=overwrite)

        translation_importer = TranslationImporter(self.env.cr, verbose=False)
        IrAttachment = self.env['ir.attachment']

        for module in modules:
            if Manifest.for_addon(module, display_warning=False):
                continue
            for lang in langs:
                for lang_ in get_base_langs(lang):
                    # Translations for imported data modules only works with imported po files
                    attachment = IrAttachment.sudo().search([
                        ('name', '=', f"{module}_{lang_}.po"),
                        ('url', '=', f"/{module}/i18n/{lang_}.po"),
                        ('type', '=', 'binary'),
                    ], limit=1)
                    if attachment.raw:
                        try:
                            with io.BytesIO(attachment.raw) as fileobj:  # use BytesIO to set the name
                                fileobj.name = attachment.name
                                translation_importer.load(fileobj, 'po', lang, module=module)
                        except Exception:   # noqa: BLE001
                            _logger.warning('module %s: failed to load translation attachment %s for language %s', module, attachment.name, lang)
                if lang != 'en_US' and lang not in translation_importer.imported_langs:
                    _logger.info('module %s: no translation for language %s', module, lang)

        translation_importer.save(overwrite=overwrite)

    @api.depends('name')
    def _get_latest_version(self):
        imported_modules = self.filtered(lambda m: m.imported and m.latest_version)
        for module in imported_modules:
            module.installed_version = module.latest_version
        super(IrModuleModule, self - imported_modules)._get_latest_version()

    @api.depends('icon')
    def _get_icon_image(self):
        super()._get_icon_image()
        IrAttachment = self.env["ir.attachment"]
        for module in self.filtered('imported'):
            attachment = IrAttachment.sudo().search([
                ('url', '=', module.icon),
                ('type', '=', 'binary'),
                ('res_model', '=', 'ir.ui.view')
            ], limit=1)
            if attachment:
                module.icon_image = attachment.raw

    def _import_module(self, module, path, force=False, with_demo=False):
        # Do not create a bridge module for these neutralizations.
        # Do not involve specific website during import by resetting
        # information used by website_id's context.
        self = self.with_context(website_id=None)  # noqa: PLW0642

        known_mods = self.search([])
        installed_mods = [m.name for m in known_mods if m.state == 'installed']

        terp = Manifest._from_path(path, env=self.env)
        if not terp:
            return False
        values = self._get_imported_manifest_values(terp, with_demo)

        dependencies_to_install = self._import_module_dependencies_to_install(terp, known_mods, installed_mods)
        if dependencies_to_install:
            _logger.info("Unmet dependencies during import of %s: %s", module, dependencies_to_install.mapped('name'))
            dependencies_to_install.button_immediate_install()
            # Rebrowse to use the new registry
            return self.env[self._name].browse(self._ids)._import_module(module, path, force=force, with_demo=with_demo)
        elif 'web_studio' not in installed_mods and _is_studio_custom(path):
            raise UserError(_("Studio customizations require the Odoo Studio app."))

        mod = known_mods.filtered(lambda m: m.name == module)
        if mod:
            mod.write(dict(state='installed', **values))
            mode = 'update' if not force else 'init'
        else:
            assert terp.get('installable', True), "Module not installable"
            mod = self.create(dict(name=module, state='installed', imported=True, **values))
            mode = 'init'

        base_dir = pathlib.Path(path)
        exclude_list = set()
        for pattern in terp.get('cloc_exclude', []):
            exclude_list.update(str(p.relative_to(base_dir)) for p in base_dir.glob(pattern) if p.is_file())

        self._load_data_files(module, path, terp, mode, with_demo, exclude_list)
        self._load_static_attachments(module, path, exclude_list, base_dir)
        self._load_translation_attachments(module, path, mod)
        self._load_assets(module, terp)

        self.env['ir.module.module']._load_module_terms(
            [module],
            [lang for lang, _name in self.env['res.lang'].get_installed()],
            overwrite=True,
        )
        self._setup_welcome_article(module)

        mod._update_from_terp(terp)
        self.env.cr.flush()
        _logger.info("Successfully imported module '%s'", module)

        return True

    @api.model
    def _get_imported_manifest_values(self, terp, with_demo):
        values = self.get_values_from_terp(terp)
        try:
            icon_path = terp.raw_value('icon') or opj(terp.name, 'static/description/icon.png')
            file_path(icon_path, env=self.env, check_exists=True)
            values['icon'] = '/' + icon_path
        except OSError:
            pass  # keep the default icon
        values['latest_version'] = terp.version
        if self.env.context.get('data_module'):
            values['is_industry'] = True
        if with_demo:
            values['demo'] = True
        return values

    @api.model
    def _import_module_dependencies_to_install(self, terp, known_mods, installed_mods):
        """ Return the dependencies of the module described by ``terp``
        that aren't installed yet, as an ``ir.module.module`` recordset
        ready to install. Raises if any of them don't exist at all. """
        unmet_dependencies = set(terp.get('depends', [])).difference(installed_mods)
        if not unmet_dependencies:
            return self.env['ir.module.module']

        wrong_dependencies = unmet_dependencies.difference(known_mods.mapped("name"))
        if wrong_dependencies:
            raise UserError(_("Unknown module dependencies:\n - %s", "\n - ".join(wrong_dependencies)))
        return known_mods.filtered(lambda mod: mod.name in unmet_dependencies)

    @api.model
    def _load_data_files(self, module, path, terp, mode, with_demo, exclude_list):
        kind_of_files = ['data', 'init_xml']
        if with_demo:
            kind_of_files.append('demo')
        for kind in kind_of_files:
            for filename in terp.get(kind, []):
                ext = os.path.splitext(filename)[1].lower()
                if ext not in ('.xml', '.csv', '.sql'):
                    _logger.info("module %s: skip unsupported file %s", module, filename)
                    continue
                _logger.info("module %s: loading %s", module, filename)
                noupdate = ext == '.csv' and kind == 'init_xml'
                pathname = opj(path, filename)
                idref = {}
                convert_file(self.env, module, filename, idref, mode, noupdate, pathname=pathname)
                if filename in exclude_list and idref:
                    cloc_exclude_vals = []
                    for xml_id, rec_id in idref.items():
                        name = _sanitize_xmlid_name(xml_id)
                        if self.env.ref(f"__cloc_exclude__.{name}", raise_if_not_found=False):
                            continue
                        cloc_exclude_vals.append({
                            'name': name,
                            'model': self.env['ir.model.data']._xmlid_lookup(xml_id)[0],
                            'module': "__cloc_exclude__",
                            'res_id': rec_id,
                        })
                    self.env['ir.model.data'].create(cloc_exclude_vals)

    @api.model
    def _load_static_attachments(self, module, path, exclude_list, base_dir):
        path_static = opj(path, 'static')
        if os.path.isdir(path_static):
            IrAttachment = self.env['ir.attachment']
            static_files = []
            for root, _dirs, files in os.walk(path_static):
                for static_file in files:
                    full_path = opj(root, static_file)
                    with file_open(full_path, 'rb', env=self.env) as fp:
                        raw = BinaryBytes(fp.read())
                    url_path = '/{}{}'.format(module, full_path.split(path)[1].replace(os.path.sep, '/'))
                    if not isinstance(url_path, str):
                        url_path = url_path.decode(sys.getfilesystemencoding())
                    filename = os.path.split(url_path)[1]
                    values = dict(
                        name=filename,
                        url=url_path,
                        res_model='ir.ui.view',
                        type='binary',
                        raw=raw,
                    )
                    # Do not create a bridge module for this check.
                    if 'public' in IrAttachment._fields:
                        # Static data is public and not website-specific.
                        values['public'] = True
                    static_files.append((full_path, values))

            created_attachments = _batch_upsert(
                self.env['ir.attachment'].sudo(), 'url', static_files,
                extra_domain=[('type', '=', 'binary'), ('res_model', '=', 'ir.ui.view')],
            )

            model_data_vals = []
            for full_path, attachment in created_attachments:
                model_data_vals.append({
                    'name': _sanitize_xmlid_name(f"attachment_{attachment.url}"),
                    'model': 'ir.attachment',
                    'module': module,
                    'res_id': attachment.id,
                })
                if str(pathlib.Path(full_path).relative_to(base_dir)) in exclude_list:
                    model_data_vals.append({
                        'name': _sanitize_xmlid_name(f"cloc_exclude_attachment_{attachment.url}"),
                        'model': 'ir.attachment',
                        'module': "__cloc_exclude__",
                        'res_id': attachment.id,
                    })
            self.env['ir.model.data'].create(model_data_vals)

    @api.model
    def _load_translation_attachments(self, module, path, mod):
        # store translation files as attachments to allow loading translations for webclient
        path_lang = opj(path, 'i18n')
        if os.path.isdir(path_lang):
            lang_files = []
            for entry in os.scandir(path_lang):
                if not entry.is_file() or not entry.name.endswith('.po'):
                    # we don't support sub-directories in i18n
                    continue
                with file_open(entry.path, 'rb', env=self.env) as fp:
                    raw = BinaryBytes(fp.read())
                lang = entry.name.split('.')[0]
                # store as binary ir.attachment
                values = {
                    'name': f'{module}_{lang}.po',
                    'url': f'/{module}/i18n/{lang}.po',
                    'res_model': 'ir.module.module',
                    'res_id': mod.id,
                    'type': 'binary',
                    'raw': raw,
                }
                lang_files.append((lang, values))

            created_attachments = _batch_upsert(
                self.env['ir.attachment'].sudo(), 'url', lang_files,
                extra_domain=[('type', '=', 'binary'), ('name', 'in', [values['name'] for _lang, values in lang_files])],
            )

            self.env['ir.model.data'].create([{
                'name': _sanitize_xmlid_name(f'attachment_{module}_{lang}'),
                'model': 'ir.attachment',
                'module': module,
                'res_id': attachment.id,
            } for lang, attachment in created_attachments])

    @api.model
    def _load_assets(self, module, terp):
        IrAsset = self.env['ir.asset']
        assets_files = []

        # Generate 'ir.asset' record values for each asset delared in the manifest
        for bundle, commands in terp.get('assets', {}).items():
            for command in commands:
                directive, target, path = IrAsset._process_command(command)
                if is_wildcard_glob(path):
                    raise UserError(_(
                        "The assets path in the manifest of imported module '%(module_name)s' "
                        "cannot contain glob wildcards (e.g., *, **).", module_name=module))
                path = path if path.startswith('/') else '/' + path # Ensures a '/' at the start
                assets_files.append((None, {
                    'name': f'{module}.{bundle}.{path}',
                    'directive': directive,
                    'target': target,
                    'path': path,
                    'bundle': bundle,
                }))

        created_assets = _batch_upsert(self.env['ir.asset'], 'name', assets_files)
        self.env['ir.model.data'].create([{
            'name': _sanitize_xmlid_name(f"{asset.bundle}_{asset.path}"),
            'model': 'ir.asset',
            'module': module,
            'res_id': asset.id,
        } for _key, asset in created_assets])

    @api.model
    def _setup_welcome_article(self, module):
        if ('knowledge.article' in self.env
            and (article_record := self.env.ref(f"{module}.welcome_article", raise_if_not_found=False))
            and article_record._name == 'knowledge.article'
            and self.env.ref(f"{module}.welcome_article_body", raise_if_not_found=False)
        ):
            body = self.env['ir.qweb']._render(f"{module}.welcome_article_body", lang=self.env.user.lang)
            article_record.write({'body': body})

    @api.model
    def _import_zipfile(self, module_file, force=False, with_demo=False):
        if not (self.env.su or self.env.user._is_admin()):
            raise AccessError(_("Only administrators can install data modules."))
        if not module_file:
            raise Exception(_("No file sent."))
        if not zipfile.is_zipfile(module_file):
            raise UserError(_('Only zip files are supported.'))

        module_names = []
        with zipfile.ZipFile(module_file, "r") as z:
            for zf in z.infolist():
                if zf.file_size > MAX_FILE_SIZE:
                    raise UserError(_("File '%s' exceed maximum allowed file size", zf.filename))

            with file_open_temporary_directory(self.env) as module_dir:
                manifest_files = sorted(_iter_zip_manifest_files(z))
                module_data_files = defaultdict(list)
                dependencies = defaultdict(list)
                for mod_name, manifest in manifest_files:
                    _manifest_path = z.extract(manifest, module_dir)
                    terp = Manifest._from_path(opj(module_dir, mod_name), env=self.env)
                    if not terp:
                        continue
                    files_to_import = terp.get('data', []) + terp.get('init_xml', []) + terp.get('update_xml', [])
                    if with_demo:
                        files_to_import += terp.get('demo', [])
                    for filename in files_to_import:
                        if os.path.splitext(filename)[1].lower() not in ('.xml', '.csv', '.sql'):
                            continue
                        module_data_files[mod_name].append('%s/%s' % (mod_name, filename))
                    dependencies[mod_name] = terp.get('depends', [])

                dirs = {d for d in os.listdir(module_dir) if os.path.isdir(opj(module_dir, d))}
                sorted_dirs = topological_sort(dependencies)
                if wrong_modules := dirs.difference(sorted_dirs):
                    raise UserError(_(
                        "No manifest found in '%(modules)s'. Can't import the zip file.",
                        modules=", ".join(wrong_modules)
                    ))

                for file in z.infolist():
                    filename = file.filename
                    mod_name = filename.split('/')[0]
                    is_data_file = filename in module_data_files[mod_name]
                    is_static = filename.startswith('%s/static' % mod_name)
                    is_translation = filename.startswith('%s/i18n' % mod_name) and filename.endswith('.po')
                    if is_data_file or is_static or is_translation:
                        z.extract(file, module_dir)

                env_sudo = self.sudo().env
                for mod_name in sorted_dirs:
                    module_names.append(mod_name)
                    try:
                        # assert mod_name.startswith('theme_')
                        path = opj(module_dir, mod_name)
                        # call import module after rebinding to the new registry
                        env_sudo[self._name]._import_module(mod_name, path, force=force, with_demo=with_demo)
                    except Exception as e:
                        self.env.transaction.invalidate_ormcache()  # _xmlid_lookup for test_import_zip_invalid_data
                        raise UserError(_(
                            "Error while importing module '%(module)s'.\n\n %(error_message)s \n\n",
                            module=mod_name, error_message=traceback.format_exc(),
                        )) from e
        return module_names

    def module_uninstall(self):
        # Delete an ir_module_module record completely if it was an imported
        # one. The rationale behind this is that an imported module *cannot* be
        # reinstalled anyway, as it requires the data files. Any attempt to
        # install it again will simply fail without trace.
        res = super().module_uninstall()
        if modules_to_delete := self.filtered('imported'):
            deleted_modules_names = modules_to_delete.mapped('name')
            _logger.info("deleting imported modules upon uninstallation: %s",
                         ", ".join(deleted_modules_names))
            modules_to_delete.unlink()
        return res

    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        if _domain_asks_for_industries(domain):
            fields_name = list(specification.keys())
            modules_list = self._get_modules_from_apps(fields_name, 'industries', False, domain, offset=offset)
            return {
                'length': len(modules_list) + offset,
                'records': modules_list[:(limit or 80)],
            }
        else:
            return super().web_search_read(domain, specification, offset=offset, limit=limit, order=order, count_limit=count_limit)

    def more_info(self):
        return {
            'name': _('Apps'),
            'type': 'ir.actions.act_window',
            'res_model': 'ir.module.module',
            'view_mode': 'form',
            'res_id': self.id,
            'context': self.env.context,
        }

    def web_read(self, specification):
        fields = list(specification.keys())
        module_type = self.env.context.get('module_type', 'official')
        if module_type == 'industries':
            modules_list = self._get_modules_from_apps(fields, module_type, self.env.context.get('module_name'))
            return modules_list
        else:
            return super().web_read(specification)

    @api.model
    def _get_modules_from_apps(self, fields, module_type, module_name, domain=None, limit=None, offset=None):
        if 'name' not in fields:
            fields = fields + ['name']
        domain_obj = Domain(domain or []).optimize(self)
        fields_from_domain = {cond.field_expr for cond in domain_obj.iter_conditions()}
        fields_to_ask = list(set(fields) | fields_from_domain)
        payload = {
            'params': {
                'series': major_version,
                'module_fields': fields_to_ask,
                'module_type': module_type,
                'module_name': module_name,
                'domain': domain,
                'limit': limit,
                'offset': offset,
            }
        }
        import requests  # noqa: PLC0415
        try:
            resp = self._call_apps(json.dumps(payload))
            resp.raise_for_status()
        except requests.exceptions.HTTPError:
            raise UserError(_('The list of industry applications cannot be fetched. Please try again later'))
        except requests.exceptions.ConnectionError:
            raise UserError(_('Connection to %s failed The list of industry modules cannot be fetched') % APPS_URL)

        modules_list = resp.json().get('result', [])
        existing_modules = self.search_fetch(
            [('name', 'in', [mod['name'] for mod in modules_list])], ['name']
        )
        existing_module_names = set(existing_modules.mapped('name'))
        all_modules = existing_modules
        appstore_ids = {}
        for mod in modules_list:
            module_name = mod['name']
            if module_name in existing_module_names:
                continue
            mod['icon'] = f"{APPS_URL}{mod.get('icon')}"
            mod['state'] = 'uninstalled'
            mod['is_industry'] = True
            mod['website'] = f"{APPS_URL}/apps/modules/{major_version}/{module_name}/"
            appstore_ids[mod['name']] = mod['id']
            all_modules += self.env['ir.module.module'].new(mod)

        # removes category from the domain, since it does not work (categories are different) and
        # was already applied on appstore call
        domain_without_category = domain_obj.map_conditions(
            lambda c: Domain.TRUE if c.field_expr == 'category_id' else c
        )
        results = all_modules.filtered_domain(domain_without_category).read(fields)
        for r in results:
            # need to handle some fields that are not defined with new()
            r['id'] = r['id'] if r['id'] in all_modules.ids else -appstore_ids[r['name']]
            r['icon_image'] = mod.get('icon_image')
        return results

    @api.model
    @api.ormcache('payload')
    def _call_apps(self, payload):
        headers = {'Content-type': 'application/json', 'Accept': 'text/plain'}
        import requests  # noqa: PLC0415
        return requests.post(
                f"{APPS_URL}/loempia/listdatamodules",
                data=payload,
                headers=headers,
                timeout=5.0,
            )

    @api.model
    @api.ormcache()
    def _get_industry_categories_from_apps(self):
        import requests  # noqa: PLC0415
        try:
            resp = requests.post(
                f"{APPS_URL}/loempia/listindustrycategory/{major_version}",
                json={'params': {}},
                timeout=5.0,
            )
            resp.raise_for_status()
            return resp.json().get('result', [])
        except requests.exceptions.HTTPError:
            return []
        except requests.exceptions.ConnectionError:
            return []

    def button_immediate_install_app(self):
        module_name = self.env.context.get('module_name')
        zip_data, missing_dependencies_description = self._prepare_data_module_import(module_name)
        import_module = self.env['base.import.module'].create({
            'module_file': BinaryBytes(zip_data),
            'state': 'init',
            'modules_dependencies': missing_dependencies_description,
        })
        return {
            'name': _("Install an Industry"),
            'view_mode': 'form',
            'target': 'new',
            'res_id': import_module.id,
            'res_model': 'base.import.module',
            'type': 'ir.actions.act_window',
            'context': {'data_module': True}
        }

    @api.model
    def _download_data_module_zip(self, module_name):
        """Download the zip of the given industry module from the Odoo appstore."""
        import requests  # noqa: PLC0415
        try:
            resp = requests.get(
                f"{APPS_URL}/loempia/download/data_app/{module_name}/{major_version}",
                timeout=10.0,
            )
            resp.raise_for_status()
            return resp.content
        except requests.exceptions.HTTPError:
            raise UserError(_('The module %s cannot be downloaded') % module_name)
        except requests.exceptions.ConnectionError:
            raise UserError(_('Connection to %(url)s failed, the module %(module)s cannot be downloaded.', url=APPS_URL, module=module_name))

    @api.model
    def _prepare_data_module_import(self, module_name):
        """Download the given data (industry) module from the Odoo appstore and
        check that its dependencies are available.

        :return: the zip's content, and the description of its dependencies
        """
        if not (self.env.su or self.env.user._is_admin()):
            raise AccessDenied()
        zip_data = self._download_data_module_zip(module_name)
        missing_dependencies_description, unavailable_modules = self._get_missing_dependencies(zip_data)
        if unavailable_modules:
            raise UserError(missing_dependencies_description)
        return zip_data, missing_dependencies_description

    @api.model
    def _install_data_module(self, module_name):
        """ Download and install the given data (industry) module from the Odoo
        appstore directly, without going through the confirmation wizard. Used by
        `res.config.settings` `x_industry_` fields, which install silently like
        regular `module_` fields do.
        """
        zip_data, _description = self._prepare_data_module_import(module_name)
        self.with_context(data_module=True)._import_zipfile(BytesIO(zip_data))

    @api.model
    def _get_missing_dependencies(self, zip_data):
        _modules, unavailable_modules = self._get_missing_dependencies_modules(zip_data)
        description = ''
        if unavailable_modules:
            description = _(
                "The installation of the data module would fail as the following dependencies can't"
                " be found in the addons-path:\n"
            )
            for module in unavailable_modules:
                description += "- " + module + "\n"
            description += _(
                "\nYou may need the Enterprise version to install the data module. Please visit "
                "https://www.odoo.com/pricing-plan for more information.\n"
                "If you need Website themes, it can be downloaded from https://github.com/odoo/design-themes.\n"
            )
        else:
            description = _(
                "Load demo data to test the industry's features with sample records. "
                "Do not load them if this is your production database.",
            )
        return description, unavailable_modules

    def _get_missing_dependencies_modules(self, zip_data):
        dependencies_to_install = self.env['ir.module.module']
        known_mods = self.search([('to_buy', '=', False)])
        installed_mods = [m.name for m in known_mods if m.state == 'installed']
        not_found_modules = set()
        with zipfile.ZipFile(BytesIO(zip_data), "r") as z:
            manifest_files = list(_iter_zip_manifest_files(z))
            modules_in_zip = {mod_name for mod_name, _file in manifest_files}
            for _mod_name, manifest_file in manifest_files:
                if manifest_file.file_size > MAX_FILE_SIZE:
                    raise UserError(_("File '%s' exceed maximum allowed file size", manifest_file.filename))
                try:
                    with z.open(manifest_file) as manifest:
                        terp = ast.literal_eval(manifest.read().decode())
                except Exception:
                    continue
                unmet_dependencies = set(terp.get('depends', [])).difference(installed_mods, modules_in_zip)
                dependencies_to_install |= known_mods.filtered(lambda m: m.name in unmet_dependencies)
                not_found_modules |= set(
                    mod for mod in unmet_dependencies if mod not in dependencies_to_install.mapped('name')
                )
        return dependencies_to_install, not_found_modules

    @api.model
    def search_panel_select_range(self, field_name, **kwargs):
        if field_name == 'category_id' and _domain_asks_for_industries(kwargs.get('category_domain', [])):
            categories = self._get_industry_categories_from_apps()
            return {
                'parent_field': 'parent_id',
                'values': categories,
            }
        return super().search_panel_select_range(field_name, **kwargs)

    @api.model
    @api.ormcache('module', 'lang', cache='stable')
    def _get_imported_module_translations_for_webclient(self, module, lang):
        if not lang:
            lang = self.env.context.get("lang") or 'en_US'
        IrAttachment = self.env['ir.attachment']

        def filter_func(row):
            return row.get('value') and JAVASCRIPT_TRANSLATION_COMMENT in row['comments']

        translations = {}
        for lang_ in get_base_langs(lang):
            attachment = IrAttachment.sudo().search([
                ('name', '=', f"{module}_{lang_}.po"),
                ('url', '=', f"/{module}/i18n/{lang_}.po"),
                ('res_model', '=', 'ir.module.module'),
                ('res_id', '=', self._get_id(module)),
                ('type', '=', 'binary'),
            ], limit=1)
            if attachment.raw:
                try:
                    with io.BytesIO(attachment.raw) as fileobj:  # use BytesIO to set the name
                        fileobj.name = attachment.name
                        webclient_translations = CodeTranslations._read_code_translations_file(fileobj, filter_func)
                        translations.update(webclient_translations)
                except Exception:  # noqa: BLE001
                    _logger.warning('module %s: failed to load translation attachment %s for language %s', module, attachment.name, lang)

        return {
            'messages': tuple({
                'id': src,
                'string': value,
            } for src, value in translations.items())
        }

    @api.model
    def _extract_resource_attachment_translations(self, module, lang):
        yield from super()._extract_resource_attachment_translations(module, lang)
        if not self._get(module).imported:
            return
        self.env['ir.model.data'].flush_model()
        IrAttachment = self.env['ir.attachment']
        IrAttachment.flush_model()
        module_ = module.replace('_', r'\_')
        ids = [r[0] for r in self.env.execute_query(SQL(
            """
                SELECT ia.id
                FROM ir_attachment ia
                JOIN ir_model_data imd
                ON ia.id = imd.res_id
                AND imd.model = 'ir.attachment'
                AND imd.module = %(module)s
                AND ia.res_model = 'ir.ui.view'
                AND ia.res_field IS NULL
                AND ia.res_id IS NULL
                AND (ia.url ilike %(js_pattern)s or ia.url ilike %(xml_pattern)s)
                AND ia.type = 'binary'
                ORDER BY ia.url
            """,
            module=module,
            js_pattern=f'/{module_}/static/src/%.js',
            xml_pattern=f'/{module_}/static/src/%.xml',
        ))]
        attachments = IrAttachment.browse(OrderedSet(ids))
        if not attachments:
            return
        translations = self._get_imported_module_translations_for_webclient(module, lang)
        translations = {tran['id']: tran['string'] for tran in translations['messages']}
        for attachment in attachments.filtered('raw'):
            display_path = f'addons{attachment.url}'
            if attachment.url.endswith('js'):
                extract_method = 'odoo.tools.babel:extract_javascript'
                extract_keywords = {'_t': None}
            else:
                extract_method = 'odoo.tools.translate:babel_extract_qweb'
                extract_keywords = {}
            try:
                with attachment.raw.open() as fileobj:
                    for extracted in extract.extract(extract_method, fileobj, keywords=extract_keywords):
                        lineno, message, comments = extracted[:3]
                        value = translations.get(message, '')
                        # (module, ttype, name, res_id, source, comments, record_id, value)
                        yield (module, 'code', display_path, lineno, message, comments + [JAVASCRIPT_TRANSLATION_COMMENT], None, value)
            except Exception:  # noqa: BLE001
                _logger.exception("Failed to extract terms from attachment with url %s", attachment.url)


def _sanitize_xmlid_name(name):
    """ Sanitize ``name`` so it can be used as the ``name`` part of an
    ir.model.data xmlid (dots and spaces aren't valid there). """
    return name.replace('.', '_').replace(' ', '_')


def _iter_zip_manifest_files(z):
    """ Yield (module_name, ZipInfo) for each manifest file found one
    directory level deep in the zip file ``z``. """
    for file in z.infolist():
        if file.filename.count('/') == 1 and file.filename.split('/')[1] in MANIFEST_NAMES:
            yield file.filename.split('/')[0], file


def _domain_asks_for_industries(domain):
    for condition in Domain(domain).iter_conditions():
        if condition.field_expr == 'module_type':
            if condition.operator == '=':
                if condition.value == 'industries':
                    return True
            elif condition.operator == 'in' and len(condition.value) == 1:
                if 'industries' in condition.value:
                    return True
            else:
                raise UserError(f'Unsupported domain condition {condition!r}')  # pylint: disable=missing-gettext
    return False


def _is_studio_custom(path):
    """
    Checks the to-be-imported records to see if there are any references to
    studio, which would mean that the module was created using studio

    Returns True if any of the records contains a context with the key
    studio in it, False if none of the records do
    """
    filepaths = []
    for level in os.walk(path):
        filepaths += [os.path.join(level[0], fn) for fn in level[2]]
    filepaths = [fp for fp in filepaths if fp.lower().endswith('.xml')]

    for fp in filepaths:
        root = lxml.etree.parse(fp).getroot()

        for record in root:
            # there might not be a context if it's a non-studio module
            try:
                # ast.literal_eval is like eval(), but safer
                # context is a string representing a python dict
                ctx = ast.literal_eval(record.get('context'))
                # there are no cases in which studio is false
                # so just checking for its existence is enough
                if ctx and ctx.get('studio'):
                    return True
            except Exception:
                continue
    return False


def _batch_upsert(model, match_field, files, extra_domain=None):
    """ Create or update a batch of records.

    :param model: model to upsert into (e.g. ``self.env['ir.attachment']``),
        already bound to whatever environment the caller needs
        (e.g. with ``sudo()`` applied, or not).
    :param match_field: field used to detect a pre-existing record
        (e.g. 'url' for attachments, 'name' for assets).
    :param files: list of (key, values) pairs, ``values`` being the
        model's values dict (must include ``match_field``); ``key`` is
        whatever the caller needs to build its own ir.model.data
        entries afterward.
    :param extra_domain: additional search domain narrowing what
        counts as a pre-existing record, exactly as each caller
        matched before this was factored out.
    :return: list of (key, record) for newly created records only -
        existing ones don't need a new xmlid.
    """
    if not files:
        return []
    existing_records = {
        record[match_field]: record
        for record in model.search(
            Domain(match_field, 'in', [values[match_field] for _key, values in files])
            & Domain(extra_domain or Domain.TRUE),
        )
    }

    to_create = []
    for key, values in files:
        existing = existing_records.get(values[match_field])
        if existing:
            existing.write(values)
        else:
            to_create.append((key, values))

    created_records = model.create([values for _key, values in to_create])
    return list(zip((key for key, _values in to_create), created_records))
