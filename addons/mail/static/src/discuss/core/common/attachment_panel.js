import { DateSection } from "@mail/core/common/date_section";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { AttachmentList } from "@mail/core/common/attachment_list";

import { Component, computed, signal, t, useOnChange, usePlugin, useProps } from "@odoo/owl";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { groupAttachments } from "@mail/utils/common/attachments";
import { useSequential, useVisible } from "@mail/utils/common/hooks";
import { AttachmentUploadPlugin } from "@mail/core/common/attachment_upload_plugin";

export class AttachmentPanel extends Component {
    static components = { ActionPanel, AttachmentList, DateSection };
    static template = "mail.AttachmentPanel";

    loadOlderRef = signal.ref();

    setup() {
        super.setup();
        this.sequential = useSequential();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            channel: t.instanceOf(this.store["discuss.channel"]),
            close: t.function([]).optional(),
        });
        this.thread = computed(() => this.props.channel.thread);
        this.offline = usePlugin(OfflinePlugin);
        this.attachmentUpload = usePlugin(AttachmentUploadPlugin);
        useOnChange(
            () => [this.props.channel],
            (channel) => channel.fetchMoreAttachments()
        );
        useVisible(this.loadOlderRef, (isVisible) => {
            if (isVisible) {
                this.props.channel.fetchMoreAttachments();
            }
        });
    }

    /**
     * @return {Object<string, import("@mail/utils/common/attachments").AttachmentGroup[]>}
     */
    get attachmentGroupsByDate() {
        const attachmentsByDate = {};
        for (const attachment of this.props.channel.sortedAttachments) {
            const attachments = attachmentsByDate[attachment.monthYear] ?? [];
            attachments.push(attachment);
            attachmentsByDate[attachment.monthYear] = attachments;
        }
        return Object.fromEntries(
            Object.entries(attachmentsByDate).map(([date, attachments]) => [
                date,
                groupAttachments(attachments),
            ])
        );
    }
}
