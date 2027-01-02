from odoo import api, fields, models


class ProjectTask(models.Model):
    _inherit = "project.task"

    sla_id = fields.Many2one(
        "project.sla",
        string="SLA Policy",
        compute="_compute_sla_id",
        store=True,
    )
    sla_first_response_deadline = fields.Datetime(
        string="First Response Deadline", compute="_compute_sla_deadlines", store=True
    )
    sla_resolution_deadline = fields.Datetime(
        string="Resolution Deadline", compute="_compute_sla_deadlines", store=True
    )
    sla_first_response_date = fields.Datetime(
        string="First Response Date",
    )
    sla_status = fields.Selection(
        [
            ("on_track", "On Track"),
            ("at_risk", "At Risk"),
            ("breached", "Breached"),
            ("met", "Met"),
            ("paused", "Paused"),
        ],
        string="SLA Status",
        copy=False,
    )

    sla_paused_hours = fields.Float(default=0.0)
    sla_paused_since = fields.Datetime(copy=True)

    @api.depends("project_id", "priority", "tag_ids")
    def _compute_sla_id(self):
        policies = self.env["project.sla"].sudo().search([])

        for task in self:
            best_policy = self.env["project.sla"]
            best_score = -1

            task_project_id = task.project_id.id
            task_priority = task.priority or "0"
            task_tag_ids = set(task.tag_ids.ids)

            for policy in policies:
                score = 0

                if policy.project_id:
                    if policy.project_id.id != task_project_id:
                        continue
                    score += 1

                if policy.priority:
                    if policy.priority != task_priority:
                        continue
                    score += 1

                if policy.tag_ids:
                    if not (set(policy.tag_ids.ids) & task_tag_ids):
                        continue
                    score += 1

                if score > best_score:
                    best_score = score
                    best_policy = policy

            task.sla_id = best_policy

    @api.depends("sla_id", "sla_paused_hours")
    def _compute_sla_deadlines(self):
        for task in self:
            policy = task.sla_id
            if not policy:
                task.sla_first_response_deadline = False
                task.sla_resolution_deadline = False
                continue
            start = task.create_date or fields.Datetime.now()
            task.sla_resolution_deadline = policy._plan(
                start, policy.resolution_hours + task.sla_paused_hours
            )
            if not task.sla_first_response_date:
                task.sla_first_response_deadline = policy._plan(
                    start, policy.first_response_hours + task.sla_paused_hours
                )

    def _sla_work_hours_between(self,start,end):
        self.ensure_one()
        calendar = self.sla_id.calendar_id
        if calendar:
            return calendar.get_work_hours_count(start,end,compute_leaves=False)
        return (end-start).total_second()/3600

    def _sla_start_pause(self, now):
        self.sudo().write({"sla_paused_since": now})

    def _sla_end_pause(self, now):
        for task in self.sudo():
            if task.sla_paused_since:
                task.write({
                    "sla_paused_hours": task.sla_paused_hours
                        + task._sla_work_hours_between(task.sla_paused_since, now),
                    "sla_paused_since": False,
                })

    @api.model_create_multi
    def create(self, vals_list):
        tasks = super().create(vals_list)
        tasks.filtered(lambda t: t.stage_id.pause_sla)._sla_start_pause(fields.Datetime.now())
        return tasks

    def _sla_counts_as_responder(self,partner):
        self.ensure_one()
        if not partner:
            return False
        robot = self.env.ref("base.partner_root") or self.env["res.partner"]

        return partner != self.create_uid.partner_id and partner != robot


    def _sla_register_first_response(self,partner):
        now = fields.Datetime.now()
        for task in self:
            if not task.sla_first_response_date and task._sla_counts_as_responder(partner):
                task.sla_first_response_date = now

    def message_post(self,**kwargs):
        message = super().message_post(**kwargs)
        if message.message_type == "comment":
            self._sla_register_first_response(message.author_id)
        return message

    def write(self, vals):
        if "stage_id" not in vals:
            return super().write(vals)

        new_stage = self.env["project.task.type"].browse(vals["stage_id"])
        changing = self.filtered(lambda t: t.stage_id != new_stage)
        to_respond = changing.filtered(lambda t: not t.sudo().sla_first_response_date)
        starting = changing.filtered(lambda t: not t.stage_id.pause_sla and new_stage.pause_sla)
        ending = changing.filtered(lambda t: t.stage_id.pause_sla and not new_stage.pause_sla)

        res = super().write(vals)

        now = fields.Datetime.now()
        starting._sla_start_pause(now)
        ending._sla_end_pause(now)
        to_respond._sla_register_first_response(self.env.user.partner_id)
        return res
