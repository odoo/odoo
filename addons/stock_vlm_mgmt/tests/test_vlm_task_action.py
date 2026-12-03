# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from unittest.mock import patch

from odoo.addons.base.tests.common import BaseCommon


class TestVlmTaskAction(BaseCommon):
    def test_command_preserves_distinct_coordinates(self):
        tray_type = self.env["stock.location.vlm.tray.type"].create(
            {"name": "Test tray", "code": "TEST", "rows": 4, "cols": 4}
        )
        tray = self.env["stock.location.vlm.tray"].create(
            {"name": "Test tray", "tray_type_id": tray_type.id}
        )
        task = self.env["stock.vlm.task"].create(
            {"tray_id": tray.id, "state": "pending", "task_type": "put"}
        )
        wizard = (
            self.env["stock.vlm.task.action"]
            .with_context(default_vlm_task_id=task.id)
            .create({"vlm_task_id": task.id, "pos_x": 1, "pos_y": 2})
        )
        with patch.object(
            type(task), "action_command_task", return_value=("zero_quantity", task)
        ) as command:
            wizard.action_command()
        command.assert_called_once()
        self.assertEqual((task.pos_x, task.pos_y), (1, 2))
