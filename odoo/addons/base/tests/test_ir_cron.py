# ruff: noqa: E201, E241, E272, E301, E306

import contextlib
import secrets
import textwrap
import time
from contextlib import closing
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ConcurrencyError
from odoo.tests import RecordCapturer, TransactionCase, freeze_time, tagged
from odoo.tools import mute_logger

from odoo.addons.base.models.ir_cron import (
    MIN_DELTA_BEFORE_DEACTIVATION,
    MIN_FAILURE_COUNT_BEFORE_DEACTIVATION,
    MIN_TIME_PER_JOB,
    IrCron,
)


class CronMixinCase:
    def capture_triggers(self, cron_id=None):
        """
        Get a context manager to get all cron triggers created during
        the context lifetime. While in the context, it exposes the
        triggers created so far from the beginning of the context. When
        the context exits, it doesn't capture new triggers anymore.

        The triggers are accessible on the `records` attribute of the
        returned object.

        :param cron_id: An optional cron record id (int) or xmlid (str)
                        to only capture triggers for that cron.
        """
        if isinstance(cron_id, str):  # xmlid case
            cron_id = self.env.ref(cron_id).id

        return RecordCapturer(
            model=self.env['ir.cron.trigger'].sudo(),
            domain=[('cron_id', '=', cron_id)] if cron_id else []
        )

    @classmethod
    def _get_cron_data(cls, env, priority=5):
        unique = secrets.token_urlsafe(8)
        return {
            'name': f'Dummy cron for TestIrCron {unique}',
            'state': 'code',
            'code': '',
            'model_id': env.ref('base.model_res_partner').id,
            'model_name': 'res.partner',
            'user_id': env.uid,
            'active': True,
            'interval_number': 1,
            'interval_type': 'days',
            'nextcall': fields.Datetime.now() + timedelta(hours=1),
            'lastcall': False,
            'priority': priority,
        }

    @classmethod
    def _get_partner_data(cls, env):
        unique = secrets.token_urlsafe(8)
        return {'name': f'Dummy partner for TestIrCron {unique}'}


@tagged('at_install', '-post_install')
class TestIrCron(TransactionCase, CronMixinCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.frozen_datetime = cls.startClassPatcher(freeze_time(cls.cr.now()))
        cls.cron = cls.env['ir.cron'].create(cls._get_cron_data(cls.env))
        cls.partner = cls.env['res.partner'].create(cls._get_partner_data(cls.env))

    def setUp(self):
        super().setUp()
        self.partner.write(self._get_partner_data(self.env))
        self.cron.write(self._get_cron_data(self.env))

        domain = [('cron_id', '=', self.cron.id)]
        self.env['ir.cron.trigger'].search(domain).unlink()
        self.env['ir.cron.progress'].search(domain).unlink()

        # this ensures that cr.now() returns the frozen datetime, which is
        # useful for knowing remaining jobs after "some time"
        self.patch(self.env.cr, 'now', self.frozen_datetime)

    def test_cron_direct_trigger(self):
        self.cron.code = textwrap.dedent(f"""\
            model.search(
                [("id", "=", {self.partner.id})]
            ).write(
                {{"name": "You have been CRONWNED"}}
            )
        """)

        registry = self.cron.pool
        with self.registry_test_mode(), patch.object(registry, 'cursor', side_effect=registry.cursor, autospec=True) as cursor_method:
            self.cron.method_direct_trigger()
            self.assertEqual(cursor_method.call_count, 1, "Should create a new transaction for direct trigger")

        self.assertEqual(self.cron.lastcall, fields.Datetime.now())
        self.assertEqual(self.partner.name, 'You have been CRONWNED')

    def test_cron_direct_trigger_exception(self):
        self.cron.code = textwrap.dedent("raise UserError('oops')")
        with (
            self.registry_test_mode(),
            self.assertLogs('odoo.addons.base.models.ir_cron', 40),  # logging.ERROR
            self.registry.cursor() as cron_cr,
        ):
            action = self.cron.with_env(self.env(cr=cron_cr)).method_direct_trigger()

        self.assertNotEqual(action, True)
        action_params = action.pop('params')
        self.assertEqual(action, {'type': 'ir.actions.client', 'tag': 'display_exception'})
        self.assertEqual(list(action_params), ['code', 'message', 'data'])
        self.assertEqual(list(action_params['data']), ['name', 'message', 'arguments', 'timestamp', 'context', 'debug'])

    def test_cron_no_job_ready(self):
        self.cron.nextcall = fields.Datetime.now() + timedelta(days=1)
        self.cron.flush_recordset()

        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertNotIn(self.cron.id, [job['id'] for job in ready_jobs])

    def test_cron_ready_by_nextcall(self):
        self.cron.nextcall = fields.Datetime.now()
        self.cron.flush_recordset()

        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertIn(self.cron.id, [job['id'] for job in ready_jobs])

    def test_cron_ready_by_trigger(self):
        self.cron._trigger()
        self.env['ir.cron.trigger'].flush_model()

        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertIn(self.cron.id, [job['id'] for job in ready_jobs])

    def test_cron_unactive_never_ready(self):
        self.cron.active = False
        self.cron.nextcall = fields.Datetime.now()
        self.env.flush_all()

        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertNotIn(self.cron.id, [job['id'] for job in ready_jobs])

    def test_cron_ready_jobs_order(self):
        cron_avg = self.cron.copy()
        cron_avg.priority = 5  # average priority

        cron_high = self.cron.copy()
        cron_high.priority = 0  # highest priority

        cron_low = self.cron.copy()
        cron_low.priority = 10  # lowest priority

        crons = cron_high | cron_avg | cron_low  # order is important
        crons.write({'nextcall': fields.Datetime.now()})
        crons.flush_recordset()
        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)

        self.assertEqual(
            [job['id'] for job in ready_jobs if job['id'] in crons._ids],
            list(crons._ids),
        )

    def test_cron_skip_unactive_triggers(self):
        # Situation: an admin disable the cron and another user triggers
        # the cron to be executed *now*, the cron shouldn't be ready and
        # the trigger should not be stored.

        self.cron.active = False
        self.cron.nextcall = fields.Datetime.now() + timedelta(days=2)
        self.cron.flush_recordset()
        with self.capture_triggers() as capture:
            self.cron._trigger()

        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertNotIn(self.cron.id, [job['id'] for job in ready_jobs],
            "the cron shouldn't be ready")
        self.assertFalse(capture.records, "trigger should has been skipped")

    def test_cron_keep_future_triggers(self):
        # Situation: yesterday an admin disabled the cron, while the
        # cron was disabled, another user triggered it to run today.
        # In case the cron as been re-enabled before "today", it should
        # run.

        # go yesterday
        self.frozen_datetime.tick(delta=timedelta(days=-1))

        # admin disable the cron
        self.cron.active = False
        self.cron.nextcall = fields.Datetime.now() + timedelta(days=10)
        self.cron.flush_recordset()

        # user triggers the cron to run *tomorrow of yesterday (=today)
        with self.capture_triggers() as capture:
            self.cron._trigger(at=fields.Datetime.now() + timedelta(days=1))

        # admin re-enable the cron
        self.cron.active = True
        self.cron.flush_recordset()

        # go today, check the cron should run
        self.frozen_datetime.tick(delta=timedelta(days=1))
        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertIn(self.cron.id, [job['id'] for job in ready_jobs],
            "cron should be ready")
        self.assertTrue(capture.records, "trigger should has been kept")

    def test_cron_process_job(self):
        Progress = self.env['ir.cron.progress']
        default_progress_values = {'done': 0, 'remaining': 0, 'timed_out_counter': 0}
        ten_days_ago = fields.Datetime.now() - MIN_DELTA_BEFORE_DEACTIVATION - timedelta(days=2)
        almost_failed = MIN_FAILURE_COUNT_BEFORE_DEACTIVATION - 1
        frozen_datetime = self.frozen_datetime

        def nothing(cron):
            state = {'call_count': 0}
            def f(self):
                state['call_count'] += 1
            return f, state

        def success_121(cron):
            state = {'call_count': 0}
            CALL_TARGET = 121
            def f(self):
                frozen_datetime.tick(delta=timedelta(seconds=1))
                state['call_count'] += 1
                self.env['ir.cron']._commit_progress(
                    processed=1,
                    remaining=CALL_TARGET - state['call_count']
                )
            return f, state

        def success_5(cron):
            state = {'call_count': 0}
            CALL_TARGET = 5
            def f(self):
                state['call_count'] += 1
                self.env['ir.cron']._commit_progress(
                    processed=1,
                    remaining=CALL_TARGET - state['call_count']
                )
            return f, state

        def end_time(cron):
            state = {
                'call_count': 0,
                'remaining': MIN_TIME_PER_JOB + 1,
            }
            def f(self):
                state['call_count'] += 1
                while self.env['ir.cron']._commit_progress(remaining=state['remaining']):
                    state['remaining'] -= 1
                    frozen_datetime.tick(delta=timedelta(seconds=1))
                    self.env['ir.cron']._commit_progress(1)
            return f, state

        def failure(cron):
            state = {'call_count': 0}
            def f(self):
                state['call_count'] += 1
                raise ValueError
            return f, state

        def failure_partial(cron):
            state = {'call_count': 0}
            CALL_TARGET = 5
            def f(self):
                state['call_count'] += 1
                self.env['ir.cron']._commit_progress(
                    processed=1,
                    remaining=CALL_TARGET - state['call_count']
                )
                raise ValueError
            return f, state

        def failure_fully(cron):
            state = {'call_count': 0}
            def f(self):
                state['call_count'] += 1
                self.env['ir.cron']._commit_progress(1, remaining=0)
                raise ValueError
            return f, state

        def concurrency_f(cron):
            state = {'call_count': 0}
            def f(self):
                state['call_count'] += 1
                raise ConcurrencyError
            return f, state

        CASES = [
            #                 IN                    |                 OUT
            #       callback, curr_failures, trigger, ready, done_count, fail_count, active,
            (        nothing,             0,   False, False,          0,          0,  True),
            (        nothing, almost_failed,   False, False,          0,          0,  True),
            (    success_121,             0,    True,  True,          1,          0,  True),
            (    success_121, almost_failed,    True,  True,          1,          0,  True),
            (      success_5,             0,   False,  True,          1,          0,  True),
            (      success_5, almost_failed,   False,  True,          1,          0,  True),
            (       end_time,             0,    True,  True,        120,          0,  True),
            (  concurrency_f,             0,   False,  True,          0,          1,  True),
            (        failure,             0,   False, False,          0,          1,  True),
            (        failure, almost_failed,   False, False,          0,          0, False),
            (failure_partial,             0,   False,  True,          1,          1,  True),
            (failure_partial, almost_failed,   False, False,          1,          0, False),
            (  failure_fully,             0,   False, False,          1,          1,  True),
            (  failure_fully, almost_failed,   False, False,          1,          0, False),
        ]

        for cb, curr_failures, trigger, ready, done_count, fail_count, active in CASES:
            with self.subTest(cb=cb.__name__, failure=curr_failures), closing(self.cr.savepoint()):
                self.cron.write({
                    'active': True,
                    'failure_count': curr_failures,
                    'first_failure_date': ten_days_ago if curr_failures else None
                })
                with self.capture_triggers(self.cron.id) as capture:
                    if trigger:
                        self.cron._trigger()

                with self.registry_test_mode():
                    cb, state = cb(self.cron)
                    with mute_logger('odoo.addons.base.models.ir_cron'),\
                            patch.object(self.registry['ir.actions.server'], 'run', cb),\
                            self.registry.cursor() as cr:
                        self.registry['ir.cron']._process_job(
                            cr,
                            {**self.cron.read(load=None)[0], **default_progress_values}
                        )
                self.cron.invalidate_recordset()
                capture.records.invalidate_recordset()

                self.assertEqual(state['call_count'], 1, "_progress_job only runs the action once, the loop retries it")
                (self.assertIn if ready else self.assertNotIn)(
                    self.cron.id, [job['id'] for job in self.cron._get_all_ready_jobs(self.env.cr)])
                self.assertEqual(sum(Progress.search([('cron_id', '=', self.cron.id), ('done', '>=', 1)]).mapped('done')), done_count)
                self.assertEqual(self.cron.failure_count, fail_count)
                self.assertEqual(self.cron.active, active)

    def test_cron_retrigger(self):
        Trigger = self.env['ir.cron.trigger']
        Progress = self.env['ir.cron.progress']
        default_progress_values = {'done': 0, 'remaining': 0, 'timed_out_counter': 0}
        frozen_datetime = self.frozen_datetime

        CALL_TARGET = 3
        mocked_run_state = {'call_count': 0, 'duration': 0}

        def mocked_run(self):
            frozen_datetime.tick(delta=timedelta(seconds=mocked_run_state['duration']))
            mocked_run_state['call_count'] += 1
            self.env['ir.cron']._commit_progress(
                processed=1,
                remaining=CALL_TARGET - mocked_run_state['call_count'],
            )

        self.cron._trigger()
        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', mocked_run),
            self.registry.cursor() as cr,
        ):
            # make it run 10 times, 120 seconds in total
            mocked_run_state['duration'] = 120 / 10
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress_values}
            )

        self.assertEqual(
            mocked_run_state['call_count'], 1,
            "Function ran only once",
        )
        self.assertEqual(
            Progress.search_count([('done', '=', 1), ('cron_id', '=', self.cron.id)]), 1,
            'There should be 1 progress log for this cron',
        )
        self.assertEqual(
            Trigger.search_count([('cron_id', '=', self.cron.id)]), 1,
            "One trigger should have been kept",
        )

        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', mocked_run),
            self.registry.cursor() as cr,
        ):
            # make it run 20 times, 120 seconds in total
            mocked_run_state['duration'] = 120 / 20
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress_values}
            )

        self.assertEqual(
            mocked_run_state['call_count'], 2,
            '`run` should have been called 2 times',
        )
        self.assertEqual(
            Progress.search_count([('done', '=', 1), ('cron_id', '=', self.cron.id)]), 2,
            'There should be 2 progress log for this cron',
        )
        self.assertEqual(
            Trigger.search_count([('cron_id', '=', self.cron.id)]), 1,
            "One trigger should have been kept",
        )

        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', mocked_run),
            self.registry.cursor() as cr,
        ):
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress_values}
            )

        self.assertEqual(
            mocked_run_state['call_count'], CALL_TARGET,
            '`run` should have been called one additional time',
        )
        self.assertEqual(
            Progress.search_count([('done', '=', 1), ('cron_id', '=', self.cron.id)]), 3,
            'There should be 3 progress log for this cron',
        )
        ready_jobs = self.registry['ir.cron']._get_all_ready_jobs(self.cr)
        self.assertNotIn(
            self.cron.id, [job['id'] for job in ready_jobs],
            'The cron has finished executing'
        )

    def test_cron_failed_increase(self):
        self.cron._trigger()
        self.env.flush_all()
        default_progress = {'done': 0, 'remaining': 0, 'timed_out_counter': 0}
        with self.registry_test_mode():
            with (
                patch.object(self.registry['ir.actions.server'], 'run', side_effect=Exception),
                patch.object(self.registry['ir.cron'], '_notify_admin') as notify,
                mute_logger('odoo.addons.base.models.ir_cron'),
                self.registry.cursor() as cr,
            ):
                self.registry['ir.cron']._process_job(
                    cr,
                    {**self.cron.read(load=None)[0], **default_progress}
                )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 1, 'The cron should have failed once')
        self.assertEqual(self.cron.active, True, 'The cron should still be active')
        self.assertFalse(notify.called)

        self.cron.failure_count = 4

        self.cron._trigger()
        self.env.flush_all()
        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', side_effect=Exception),
            patch.object(self.registry['ir.cron'], '_notify_admin') as notify,
            mute_logger('odoo.addons.base.models.ir_cron'),
            self.registry.cursor() as cr,
        ):
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 5, 'The cron should have failed one more time but not reset (due to time)')
        self.assertEqual(self.cron.active, True, 'The cron should not have been deactivated due to time constraint')
        self.assertFalse(notify.called)

        self.cron.failure_count = 3
        self.cron.first_failure_date = fields.Datetime.now() - timedelta(days=10)

        self.cron._trigger()
        self.env.flush_all()
        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', side_effect=Exception),
            patch.object(self.registry['ir.cron'], '_notify_admin') as notify,
            mute_logger('odoo.addons.base.models.ir_cron'),
            self.registry.cursor() as cr,
        ):
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 4, 'The cron should have failed one more time but not reset (due to time)')
        self.assertEqual(self.cron.active, True, 'The cron should not have been deactivated due to fail count constraint')
        self.assertTrue(notify.called, 'Warning notification should be sent')

        self.cron.failure_count = 9  # next is 10 (see throttling)
        self.cron.first_failure_date = fields.Datetime.now() - timedelta(days=5)

        self.cron._trigger()
        self.env.flush_all()
        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', side_effect=Exception),
            patch.object(self.registry['ir.cron'], '_notify_admin') as notify,
            mute_logger('odoo.addons.base.models.ir_cron'),
            self.registry.cursor() as cr,
        ):
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 10, 'The cron should have failed one more time but not reset (due to time)')
        self.assertEqual(self.cron.active, True, 'The cron should not have been deactivated due to time constraint')
        self.assertTrue(notify.called, 'Warning notification should be sent')

        self.cron.failure_count = 4
        self.cron.first_failure_date = fields.Datetime.now() - timedelta(days=8)

        self.cron._trigger()
        self.env.flush_all()
        with (
            self.registry_test_mode(),
            patch.object(self.registry['ir.actions.server'], 'run', side_effect=Exception),
            patch.object(self.registry['ir.cron'], '_notify_admin') as notify,
            mute_logger('odoo.addons.base.models.ir_cron'),
            self.registry.cursor() as cr,
        ):
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 0, 'The cron should have failed one more time and reset to 0')
        self.assertEqual(self.cron.active, False, 'The cron should have been deactivated after 5 failures')
        self.assertTrue(notify.called, "Admin must be notified")

    def test_cron_timeout_failure(self):
        self.cron._trigger()
        progress = self.env['ir.cron.progress'].create([{
                'cron_id': self.cron.id,
                'remaining': 0,
                'done': 0,
                'timed_out_counter': 3,
        }])
        self.env.flush_all()
        with self.registry_test_mode(), mute_logger('odoo.addons.base.models.ir_cron'), self.registry.cursor() as cr:
            self.registry['ir.cron']._process_job(
                cr,
                {**progress.read(fields=['done', 'remaining', 'timed_out_counter'], load=None)[0], 'progress_id': progress.id, **self.cron.read(load=None)[0]}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 1, 'The cron should have failed once')
        self.assertEqual(self.cron.active, True, 'The cron should still be active')

        self.cron._trigger()
        with self.registry_test_mode(), self.registry.cursor() as cr:
            self.registry['ir.cron']._process_job(
                cr,
                {**progress.read(fields=['done', 'remaining', 'timed_out_counter'], load=None)[0], 'progress_id': progress.id, **self.cron.read(load=None)[0]}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 0, 'The cron should have succeeded and reset the counter')

    def test_cron_timeout_success(self):
        self.cron._trigger()
        progress = self.env['ir.cron.progress'].create([{
                'cron_id': self.cron.id,
                'remaining': 0,
                'done': 0,
                'timed_out_counter': 3,
        }])
        self.env.flush_all()
        with self.registry_test_mode(), mute_logger('odoo.addons.base.models.ir_cron'), self.registry.cursor() as cr:
            self.registry['ir.cron']._process_job(
                cr,
                {**progress.read(fields=['done', 'remaining', 'timed_out_counter'], load=None)[0], 'progress_id': progress.id, **self.cron.read(load=None)[0]}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 1, 'The cron should have failed once')
        self.assertEqual(self.cron.active, True, 'The cron should still be active')

        self.cron._trigger()
        with self.registry_test_mode(), self.registry.cursor() as cr:
            self.registry['ir.cron']._process_job(
                cr,
                {**progress.read(fields=['done', 'remaining', 'timed_out_counter'], load=None)[0], 'progress_id': progress.id, **self.cron.read(load=None)[0]}
            )

        self.env.invalidate_all()
        self.assertEqual(self.cron.failure_count, 0, 'The cron should have succeeded and reset the counter')

    def test_acquire_processed_job(self):
        # Test acquire job on already processed jobs
        job = self.env['ir.cron']._acquire_one_job(self.cr, self.cron.id)
        self.assertEqual(job, None, "No error should be thrown, job should just be none")

    @contextlib.contextmanager
    def patch_cron_process_jobs_loop(self):
        """ Yield a simplified function for testing `_process_jobs_loop`. """
        self.cron.active = True
        self.cron.search([('id', 'not in', self.cron.ids)]).active = False  # deactivate all other for the test

        with (
            self.registry_test_mode(),
            self.registry.cursor() as cr,
        ):
            def process_jobs(**kw):
                kw.setdefault('job_ids', self.cron.ids)
                return IrCron._process_jobs_loop(cr, **kw)
            yield process_jobs

    def patch_run_job(self, exception=None, partially_done=False):
        def mocked_run(self):
            if exception is not None:
                raise exception
            if partially_done:
                self.env['ir.cron']._commit_progress(processed=1, remaining=1)
                # or just retrigger?
        return patch.object(self.registry['ir.actions.server'], 'run', side_effect=mocked_run, autospec=True)

    def test_cron_process_jobs_simple(self):
        with (
            self.patch_cron_process_jobs_loop() as process_jobs,
            self.patch_run_job() as run,
        ):
            cron = self.cron.create(self._get_cron_data(self.env))
            cron._trigger()
            self.cron._trigger()
            all_cron = cron + self.cron
            process_jobs(job_ids=all_cron.ids)
            self.assertTrue(all(
                any(action == call.args[0] for call in run.mock_calls if call.args)
                for action in all_cron.ir_actions_server_id
            ), "all jobs called at least once")

    def test_cron_process_jobs_status_partial(self):
        with (
            self.patch_cron_process_jobs_loop() as process_jobs,
            self.patch_run_job(partially_done=True) as run,
        ):
            self.cron._trigger()
            process_jobs()
            run.assert_called_once()

    def test_cron_process_jobs_status_failed(self):
        with (
            self.patch_cron_process_jobs_loop() as process_jobs,
            self.patch_run_job(exception=Exception) as run,
            mute_logger(IrCron.__module__),  # mute the exception
        ):
            self.cron._trigger()
            process_jobs()
            run.assert_called_once()

    def test_cron_process_jobs_locked(self):
        with (
            self.patch_cron_process_jobs_loop() as process_jobs,
            self.patch_run_job() as run,
            # simulate that record is locked
            patch.object(IrCron, '_acquire_one_job', return_value=None) as acquire,
            patch.object(time, 'monotonic', side_effect=lambda: 42 + run.call_count),
        ):
            self.cron._trigger()
            process_jobs()
            run.assert_not_called()
            acquire.assert_called_once()

    def test_cron_commit_progress(self):
        with self.registry_test_mode(), self.registry.cursor() as cr:
            cron = self.cron.with_env(self.cron.env(cr=cr, context={'cron_id': self.cron.id}))

            def add_progress():
                progress = cron.env['ir.cron.progress'].create({'cron_id': cron.id})
                return cron.with_context(ir_cron_progress_id=progress.id), progress

            # check remaining time
            cron, progress = add_progress()
            result = cron._commit_progress()
            self.assertEqual(result, float('inf'))
            result = cron.with_context(cron_end_time=time.monotonic() - 1)._commit_progress()
            self.assertEqual(result, 0)

            # check remaining count
            cron, progress = add_progress()
            cron._commit_progress(remaining=5)
            self.assertEqual(progress.done, 0)
            self.assertEqual(progress.remaining, 5)
            cron._commit_progress(processed=3, remaining=7)
            self.assertEqual(progress.done, 3)
            self.assertEqual(progress.remaining, 7)

            # check processed count
            cron, progress = add_progress()
            cron._commit_progress(remaining=5)
            cron._commit_progress(2)
            self.assertEqual(progress.done, 2)
            self.assertEqual(progress.remaining, 3)
            cron._commit_progress(2)
            self.assertEqual(progress.done, 4)
            self.assertEqual(progress.remaining, 1)
            cron._commit_progress(2)
            self.assertEqual(progress.done, 6)
            self.assertEqual(progress.remaining, 0)

            # check deactivate flag
            cron, progress = add_progress()
            cron._commit_progress(1, deactivate=True)
            self.assertEqual(progress.done, 1)
            self.assertEqual(progress.deactivate, True)
            cron._commit_progress(1)
            self.assertEqual(progress.done, 2)
            self.assertEqual(progress.deactivate, True)

    def test_cron_deactivate(self):
        default_progress_values = {'done': 0, 'remaining': 0, 'timed_out_counter': 0}

        def mocked_run(self):
            self.env['ir.cron']._commit_progress(processed=1, remaining=0, deactivate=True)

        self.cron._trigger()
        self.env.flush_all()
        with self.registry_test_mode(), patch.object(self.registry['ir.actions.server'], 'run', mocked_run), self.registry.cursor() as cr:
            self.registry['ir.cron']._process_job(
                cr,
                {**self.cron.read(load=None)[0], **default_progress_values}
            )

        self.env.invalidate_all()
        self.assertFalse(self.cron.active)

    def test_cron_dst_transition(self):
        """Check that the scheduled time remains constant after DST transitions."""
        self.cron.user_id.tz = 'Europe/Brussels'

        def run_dst(nextcall):
            with (
                self.registry_test_mode(),
                self.registry.cursor() as cr,
                patch.object(cr, 'now', return_value=nextcall + timedelta(hours=12)),
            ):
                self.cron.nextcall = nextcall
                self.registry['ir.cron']._process_job(
                    cr,
                    dict(self.cron.read(load=None)[0], done=0, remaining=0, timed_out_counter=0),
                )
            return self.cron.nextcall

        with self.subTest("Reschedule cron after entering DST"):
            pre_dst = fields.Datetime.from_string('2026-03-29 00:30:00')
            nextcall = run_dst(pre_dst)
            self.assertEqual(
                (nextcall - pre_dst).total_seconds() / 3600,
                23.0,
                "Next call should be 23 hours after previous call when entering DST",
            )
            pre_dst_cet = fields.Datetime.context_timestamp(self.cron, pre_dst)
            nextcall_cet = fields.Datetime.context_timestamp(self.cron, nextcall)
            self.assertEqual(
                nextcall_cet.strftime('%H:%M:%S'),
                pre_dst_cet.strftime('%H:%M:%S'),
                "Scheduled time shouldn't change after entering DST",
            )

        with self.subTest("Reschedule cron after leaving DST"):
            end_dst = fields.Datetime.from_string('2026-10-25 00:30:00')
            nextcall = run_dst(end_dst)
            self.assertEqual(
                (nextcall - end_dst).total_seconds() / 3600,
                25.0,
                "Next call should be 25 hours after previous call when leaving DST",
            )
            end_dst_cet = fields.Datetime.context_timestamp(self.cron, end_dst)
            nextcall_cet = fields.Datetime.context_timestamp(self.cron, nextcall)
            self.assertEqual(
                nextcall_cet.strftime('%H:%M:%S'),
                end_dst_cet.strftime('%H:%M:%S'),
                "Scheduled time shouldn't change after leaving DST",
            )


COALESCE_WINDOW_MINS = 5
COALESCE_WINDOW_SECS = COALESCE_WINDOW_MINS * 60


@tagged('-at_install', 'post_install')
@freeze_time("1999-09-30 10:32:00")
class TestIrCronTriggerCoalescing(TransactionCase, CronMixinCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cron = cls.env['ir.cron'].create(cls._get_cron_data(cls.env))

    def test_cron_trigger_coalesce_instant(self):
        with self.capture_triggers(self.cron.id) as capture:
            self.cron._trigger(coalesce=COALESCE_WINDOW_MINS)

        self.assertEqual(len(capture.records), 1)
        self.assertEqual(
            capture.records[0].call_at,
            datetime(1999, 9, 30, 10, 35),
        )

    def test_cron_trigger_coalesce_explicit(self):
        at = datetime.now() + timedelta(minutes=11)

        with self.capture_triggers(self.cron.id) as capture:
            self.cron._trigger(at=at, coalesce=COALESCE_WINDOW_MINS)

        self.assertEqual(len(capture.records), 1)
        self.assertEqual(
            capture.records[0].call_at,
            datetime(1999, 9, 30, 10, 45),
        )

    def test_cron_trigger_coalesce_same_window(self):
        now = datetime.now()
        t1 = now + timedelta(minutes=1)
        t2 = now + timedelta(minutes=2)

        with self.capture_triggers(self.cron.id) as capture:
            self.cron._trigger(at=[t1, t2], coalesce=COALESCE_WINDOW_MINS)

        self.assertEqual(len(capture.records), 2)
        call_ats = {r.call_at for r in capture.records}
        self.assertEqual(len(call_ats), 1)
        self.assertEqual(
            call_ats.pop(),
            datetime(1999, 9, 30, 10, 35)
        )

    def test_cron_trigger_coalesce_different_windows(self):
        now = datetime.now()
        t1 = now + timedelta(minutes=2)
        t2 = now + timedelta(minutes=4)

        with self.capture_triggers(self.cron.id) as capture:
            self.cron._trigger(at=[t1, t2], coalesce=COALESCE_WINDOW_MINS)

        call_ats = sorted(r.call_at for r in capture.records)
        self.assertEqual(len(call_ats), 2)
        self.assertEqual(call_ats[0], datetime(1999, 9, 30, 10, 35))
        self.assertEqual(call_ats[1], datetime(1999, 9, 30, 10, 40))
