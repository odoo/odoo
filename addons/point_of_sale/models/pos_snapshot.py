# Part of Odoo. See LICENSE file for full copyright and licensing details.

import inspect
import json
import logging

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.sql_db import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY
from odoo.tools import SQL

_logger = logging.getLogger(__name__)


def snapshot(*, version):
    """Mark a method whose result is stored for each closed session.

    The method belongs to a model inheriting pos.snapshot.mixin. It receives
    the records of one session and returns JSON data. Increase the version
    when its calculation changes, so stored data is rebuilt.

    Example, on pos.order::

        @snapshot(version=1)
        def _snapshot_order_count(self):
            return {'count': len(self)}

    When a session closes, it is called with the orders of that session and
    its result is stored, so later reads reuse it instead of computing again.
    """
    def decorator(fn):
        fn._snapshot_version = int(version)
        return fn

    return decorator


class PosSnapshotMixin(models.AbstractModel):
    """Inherited by models that provide snapshot methods.

    It queues the snapshots of the related closed sessions for a rebuild when
    their records are deleted or when one of the invalidation fields changes.
    """
    _name = 'pos.snapshot.mixin'
    _description = 'POS Snapshot Mixin'

    def _snapshot_invalidation_fields(self):
        """Fields that require the snapshots of the session to be rebuilt."""
        return []

    def _snapshot_session_path(self):
        """Path from the record to its POS session."""
        return 'session_id'

    def write(self, vals):
        res = super().write(vals)
        if not vals.keys().isdisjoint(self._snapshot_invalidation_fields()):
            self._snapshot_invalidate()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_snapshot_invalidate(self):
        self._snapshot_invalidate()

    def _snapshot_sessions(self):
        """Return the POS sessions of these records, following the session path."""
        sessions = self.mapped(self._snapshot_session_path())
        return sessions if isinstance(sessions, models.BaseModel) else self.env['pos.session'].browse(sessions)

    def _snapshot_invalidate(self):
        """Queue the snapshots of the sessions of these records to be rebuilt."""
        self.env['pos.snapshot']._enqueue(self._snapshot_sessions())


class PosSnapshot(models.Model):
    """Report results stored per closed session, so reports do not recompute unchanged data.

    Each row holds the output of one snapshot method for one session. Closing a
    session or changing its records queues a rebuild done by the daily cron;
    until then, reports compute the result live.
    """
    _name = 'pos.snapshot'
    _description = 'POS Snapshot'
    _log_access = False

    session_id = fields.Many2one('pos.session', required=True, ondelete='cascade')
    key = fields.Char(required=True)  # '<model>.<method>'
    version = fields.Integer(required=True)
    data = fields.Json()

    _session_key_uniq = models.Constraint('UNIQUE(session_id, key)', 'One snapshot per session and key.')
    _pending_idx = models.Index('(session_id) WHERE data IS NULL')

    @api.ormcache(cache='stable')
    def _keys(self):
        """Current version of every snapshot method."""
        keys = {}
        for model in self.env.registry.descendants(['pos.snapshot.mixin'], '_inherit'):
            if model == 'pos.snapshot.mixin':
                continue
            for name, fn in inspect.getmembers(self.env.registry[model], inspect.isfunction):
                if hasattr(fn, '_snapshot_version'):
                    keys[f'{model}.{name}'] = fn._snapshot_version

        return keys

    def _enqueue(self, sessions):
        """Queue the snapshots of closed sessions to be built in the background."""
        session_ids = sessions.filtered(lambda session: session.state == 'closed').ids
        keys = list(self._keys())
        if not session_ids or not keys:
            return
        self.env.cr.execute(SQL(
            """
            INSERT INTO pos_snapshot (session_id, key, version, data)
                 SELECT session_id, key, 0, NULL
                   FROM unnest(%(session_ids)s) AS session_id,
                        unnest(%(keys)s) AS key
            ON CONFLICT (session_id, key)
              DO UPDATE SET data = NULL
                  WHERE pos_snapshot.data IS NOT NULL
            """,
            session_ids=session_ids,
            keys=keys,
        ))
        if cron := self.env.ref('point_of_sale.ir_cron_pos_daily_maintenance', raise_if_not_found=False):
            cron._trigger()

    def _get(self, key, domain, session_ids):
        """Return the result of a snapshot method for each session of the records matching domain.

        The key is the model and method name. Stored results are used for the
        sessions in session_ids, so only pass sessions whose records all match
        the domain. The other sessions are computed live.

        Example, with the _snapshot_order_count method of pos.order::

            self.env['pos.snapshot']._get(
                'pos.order._snapshot_order_count',
                [('config_id', '=', 1)],
                [3]
            )

        returns {pos.session(1): {'count': 12}, pos.session(2): {'count': 4}},
        session 1 being read from storage and session 2 computed live.
        """
        model = key.rsplit('.', 1)[0]
        stored = {}
        if session_ids:
            self.env.cr.execute(SQL(
                """
                SELECT session_id, data
                  FROM pos_snapshot
                 WHERE key = %(key)s
                   AND version = %(version)s
                   AND session_id = ANY(%(session_ids)s)
                   AND data IS NOT NULL
                """,
                key=key,
                version=self._keys().get(key),
                session_ids=list(session_ids),
            ))
            stored = dict(self.env.cr.fetchall())
        live_records = self.env[model].search(Domain(domain) & Domain(self.env[model]._snapshot_session_path(), 'not in', list(stored)))
        return {
            **{self.env['pos.session'].browse(session_id): data for session_id, data in stored.items()},
            **{session: self._snapshot_method(key)(records) for session, records in live_records.grouped(lambda r: r._snapshot_sessions()).items()},
        }

    @api.ormcache('key', cache='stable')
    def _snapshot_method(self, key):
        """Return the snapshot method of a key, refusing any other method."""
        model, name = key.rsplit('.', 1)
        fn = dict(inspect.getmembers(self.env.registry[model], inspect.isfunction)).get(name)
        if not hasattr(fn, '_snapshot_version'):
            raise ValueError("Invalid snapshot key: %s" % key)
        return fn

    def _build(self, session_id):
        """Build all snapshots of a session."""
        for key, version in self._keys().items():
            model = key.rsplit('.', 1)[0]
            try:
                with self.env.cr.savepoint():
                    records = self.env[model].search([(self.env[model]._snapshot_session_path(), '=', session_id)])
                    data = self._snapshot_method(key)(records)
                    self.env.cr.execute(SQL(
                        """
                        INSERT INTO pos_snapshot (session_id, key, version, data)
                             VALUES (%(session_id)s, %(key)s, %(version)s, %(data)s::jsonb)
                        ON CONFLICT (session_id, key)
                          DO UPDATE SET version = EXCLUDED.version,
                                        data = EXCLUDED.data
                        """,
                        session_id=session_id,
                        key=key,
                        version=version,
                        data=json.dumps(data),
                    ))
            except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
                raise
            except Exception:
                _logger.exception("POS snapshot %s of session %s failed; computed live.", key, session_id)
                # Keep the row with an outdated version so a later cron run builds it again.
                self.env.cr.execute(SQL(
                    """
                    UPDATE pos_snapshot
                       SET version = -1,
                           data = 'null'::jsonb
                     WHERE session_id = %(session_id)s
                       AND key = %(key)s
                    """,
                    session_id=session_id,
                    key=key,
                ))
        # remaining queued rows belong to removed methods, drop them so the cron does not loop
        self.env.cr.execute(SQL("DELETE FROM pos_snapshot WHERE session_id = %s AND data IS NULL", session_id))

    def _cron_prepare_snapshot_data(self):
        """Rebuild outdated snapshots, then build queued sessions one at a time."""
        keys = self._keys()
        self.env.cr.execute(SQL(
            """
            UPDATE pos_snapshot AS snapshot
               SET version = current.version,
                   data = NULL
              FROM unnest(%(keys)s::varchar[], %(versions)s::int[]) AS current(key, version)
             WHERE snapshot.key = current.key
               AND snapshot.version <> current.version
               AND snapshot.data IS NOT NULL
            """,
            keys=list(keys),
            versions=list(keys.values()),
        ))
        self.env.cr.execute("""
              SELECT DISTINCT session_id
                FROM pos_snapshot
               WHERE data IS NULL
            ORDER BY session_id DESC
        """)
        session_ids = [session_id for session_id, in self.env.cr.fetchall()]
        for done, session_id in enumerate(session_ids, 1):
            self._build(session_id)
            if not self.env['ir.cron']._commit_progress(1, remaining=len(session_ids) - done):
                break
