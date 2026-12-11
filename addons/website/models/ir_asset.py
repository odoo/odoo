# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain


class IrAsset(models.Model):
    _inherit = 'ir.asset'

    key = fields.Char(copy=False) # used to resolve multiple assets in a multi-website environment
    website_id = fields.Many2one('website', ondelete='cascade')

    active_draft = fields.Integer(
        string='Draft Active State',
        default=-1,
        help='Stores the active state for this asset in the draft mode, equals to -1 if it\'s equal to the "active" field.')

    def _get_asset_params(self):
        params = super()._get_asset_params()
        params['website_id'] = self.env.website.id
        params['draft_preview'] = bool(self.env.context.get('draft_preview'))
        params['website_version'] = self.env.context.get('website_version') or False
        return params

    def _get_asset_bundle_url(self, filename, unique, assets_params, ignore_params=False):
        route_prefix = '/web/assets'
        if ignore_params: # we dont care about website id, match both
            route_prefix = '/web/assets%'
        elif website_id := assets_params.get('website_id', None):
            if version_id := assets_params.get('website_version'):
                route_prefix = f'/web/assets/{website_id}/version/{version_id}'
            elif assets_params.get('draft_preview'):
                route_prefix = f'/web/assets/{website_id}/draft'
            else:
                route_prefix = f'/web/assets/{website_id}'
        return f'{route_prefix}/{unique}/{filename}'

    def _get_related_assets(self, domain, *, website_id=None, draft_preview=False, website_version=False, **params):
        if website_id:
            domain = Domain(domain) & self.env['website'].browse(website_id).website_domain()
        assets = super()._get_related_assets(domain, **params)
        assets = assets.filter_duplicate(website_id)
        if not draft_preview or website_version:
            assets = assets.filtered(lambda a: not (a.path or '').startswith('/_custom_draft/'))
            return assets._at_website_version(website_version) if website_version else assets
        # prefer draft customizations over their published counterparts
        draft_targets = {a.target for a in assets if (a.path or '').startswith('/_custom_draft/')}
        assets = assets.filtered(lambda a: not ((a.path or '').startswith('/_custom/') and a.target in draft_targets))
        return self.browse().union(
            asset.new({'active': bool(asset.active_draft)}, origin=asset) if asset.active_draft != -1 else asset
            for asset in assets
        )

    def _get_active_addons_list(self, *, website_id=None, **params):
        """Overridden to discard inactive themes."""
        addons_list = super()._get_active_addons_list(**params)

        if not website_id:
            return addons_list

        IrModule = self.env['ir.module.module'].sudo()
        # discard all theme modules except website.theme_id
        themes = IrModule.search(IrModule.get_themes_domain()) - self.env["website"].browse(website_id).theme_id
        to_remove = set(themes.mapped('name'))

        return [name for name in addons_list if name not in to_remove]

    def filter_duplicate(self, website_id=None):
        """ Filter current recordset only keeping the most suitable asset per distinct name.
            Every non-accessible asset will be removed from the set:

              * In non website context, every asset with a website will be removed
              * In a website context, every asset from another website
        """
        if website_id is None:
            website_id = self.env.website.id
        if not website_id:
            return self.filtered(lambda asset: not asset.website_id)

        specific_asset_keys = {asset.key for asset in self if asset.website_id.id == website_id and asset.key}
        most_specific_assets = []
        for asset in self:
            if asset.website_id:
                # specific asset: add it if it's for the current website and ignore
                # it if it's for another website
                if asset.website_id.id == website_id:
                    most_specific_assets.append(asset)
                continue
            elif not asset.key:
                # no key: added either way
                most_specific_assets.append(asset)
            elif asset.key not in specific_asset_keys:
                # generic asset: add it iff for the current website, there is no
                # specific asset for this asset (based on the same `key` attribute)
                most_specific_assets.append(asset)

        return self.browse().union(most_specific_assets)

    def write(self, vals):
        """COW for ir.asset. This way editing websites does not impact other
        websites. Also this way newly created websites will only
        contain the default assets.
        """
        current_website_id = self.env.context.get('website_id')
        if not current_website_id or self.env.context.get('no_cow'):
            return super().write(vals)

        for asset in self.with_context(active_test=False):
            # No need of COW if the asset is already specific
            if asset.website_id:
                super(IrAsset, asset).write(vals)
                continue

            # If already a specific asset for this generic asset, write on it
            website_specific_asset = asset.search([
                ('key', '=', asset.key),
                ('website_id', '=', current_website_id)
            ], limit=1)
            if website_specific_asset:
                super(IrAsset, website_specific_asset).write(vals)
                continue

            copy_vals = {'website_id': current_website_id, 'key': asset.key}
            website_specific_asset = asset.copy(copy_vals)

            super(IrAsset, website_specific_asset).write(vals)

        return True

    def _at_website_version(self, version_id):
        """ Return the assets as they were at the given version. """
        overlay = self.env['website.version']._get_overlay(version_id)
        actives = overlay.get('ir.asset', {})
        files = overlay.get('website.assets', {})
        assets = []
        for asset in self:
            values = {}
            if asset.id in actives:
                values['active'] = actives[asset.id]['active']
            if asset.path in files:
                attachment_url = files[asset.path]['attachment_url']
                if not attachment_url:
                    # the file was not customized yet
                    continue
                values['path'] = attachment_url
            assets.append(asset.new(values, origin=asset) if values else asset)
        return self.browse().union(assets)

    def _website_version_capture(self):
        return [
            {'res_model': self._name, 'res_id': asset.id, 'value': {'active': asset.active}}
            for asset in self
        ]

    @api.model
    def _website_version_restore(self, lines):
        for line in lines:
            asset = self.with_context(active_test=False).browse(line.res_id).exists()
            if asset and asset.active != line.value['active']:
                asset.active_draft = int(line.value['active'])

    def _apply_active_draft(self):
        for value in (0, 1):
            self.filtered(lambda r: r.active_draft == value).write({'active': bool(value), 'active_draft': -1})
