import { onWillDestroy, usePlugin } from "@odoo/owl";
import { DropzonePlugin } from "@web/core/dropzone/dropzone_plugin";
import { KanbanRecord } from "@web/views/kanban/kanban_record";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class DashboardKanbanRecord extends KanbanRecord {
    setup() {
        super.setup();
        const action = usePlugin(ActionPlugin);
        const { record } = this.props;
        const removeDropzone = usePlugin(DropzonePlugin).add(this.rootRef, {
            label: record.data.name,
            onDrop: (files) =>
                action.doActionButton(
                    {
                        type: "upload",
                        name: "create_document_from_attachment",
                        resModel: "account.journal",
                        resIds: [record.resId],
                        context: { ...record.context, default_journal_id: record.resId },
                        onClose: () => action.doAction("soft_reload"),
                    },
                    { files }
                ),
        });
        onWillDestroy(removeDropzone);
    }
}
