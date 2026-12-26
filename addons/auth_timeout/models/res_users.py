from odoo import models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _get_lock_timeouts(self):
        """
        Return the user's configured session and inactivity timeouts.

        Delegates to the group-level `_get_lock_timeouts`, using the user's group membership
        to determine applicable timeout settings.

        :return: A dictionary of timeout types and values, as defined by `_get_lock_timeouts` on groups.
        :rtype: dict
        """
        self.ensure_one()
        # The timeouts are a policy on the session of the user: use its actual
        # membership, not the groups of the access scope (see `with_group()`).
        # Take advantage of the ormcache of `self._get_own_group_ids()` to avoid queries
        return self.env["res.groups"].browse(self._get_own_group_ids())._get_lock_timeouts()

    def _get_lock_timeout_inactivity(self):
        """
        Return the shortest applicable inactivity timeout for the user.

        Extracts the first (i.e., shortest) timeout from the "lock_timeout_inactivity"
        entry in the user's timeout configuration, if present.

        :return: Inactivity timeout in seconds, or None if not configured.
        :rtype: float or None
        """
        timeouts = self._get_lock_timeouts()
        return timeouts.get("lock_timeout_inactivity")[0][0] if timeouts.get("lock_timeout_inactivity") else None
