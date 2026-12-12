# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.addons.auth_totp.controllers.home import TRUSTED_DEVICE_AGE_DAYS

import logging
_logger = logging.getLogger(__name__)


class Auth_TotpDevice(models.Model):

    # init is overriden in res.users.apikeys to create a secret column 'key'
    # use a different model to benefit from the secured methods while not mixing
    # two different concepts

    _name = 'auth_totp.device'
    _inherit = ["res.users.apikeys"]
    _description = "Authentication Device"
    _auto = False

    # trusted devices are not restricted like API keys
    group_ids = fields.Many2many(store=False, compute='_compute_no_restrictions')
    access_ids = fields.One2many(inverse_name=None, store=False, compute='_compute_no_restrictions')

    def _compute_no_restrictions(self):
        self.group_ids = False
        self.access_ids = False

    def _set_restrictions(self, group_ids, access_vals_list):
        pass

    def _generate(self, scope, name, expiration_date, readonly=False, *, group_ids=(), access_vals_list=()):
        key = super()._generate(
            scope, name, expiration_date, readonly=readonly, group_ids=group_ids, access_vals_list=access_vals_list,
        )
        # the device is inserted with raw SQL, which bypasses the ORM cache
        self.env.user.invalidate_recordset(['totp_trusted_device_ids'])
        return key

    def _check_credentials_for_uid(self, *, scope, key, uid):
        """Return True if device key matches given `scope` for user ID `uid`"""
        assert uid, "uid is required"
        return self._check_credentials(scope=scope, key=key) == uid

    def _get_trusted_device_age(self):
        ICP = self.env['ir.config_parameter'].sudo()
        nbr_days = ICP.get_int('auth_totp.trusted_device_age', TRUSTED_DEVICE_AGE_DAYS)
        if nbr_days <= 0:
            _logger.warning("Invalid value for 'auth_totp.trusted_device_age', using default value.")
            nbr_days = TRUSTED_DEVICE_AGE_DAYS

        return nbr_days * 86400  # seconds
