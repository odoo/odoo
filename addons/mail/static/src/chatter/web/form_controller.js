import { EventBus, t, usePlugin } from "@odoo/owl";

import { x2ManyCommands } from "@web/core/orm_plugin";
import { createDocumentFragmentFromContent, isHtmlEmpty } from "@web/core/utils/html";
import { patch } from "@web/core/utils/patch";
import { FormController, formControllerProps } from "@web/views/form/form_controller";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { discussComponentRegistry } from "@mail/core/common/discuss_component_registry";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { useMaybePlugin } from "@mail/utils/common/hooks";

Object.assign(formControllerProps, {
    fullComposerBus: t.instanceOf(EventBus).optional(),
});

patch(FormController.prototype, {
    setup() {
        super.setup(...arguments);
        this.action = usePlugin(ActionPlugin);
        this.mailStore = useMaybePlugin(StorePlugin);
        this.ancestors = useAncestors({ inFormController: { fetchThreadData: true } });
    },
    onWillLoadRoot(nextConfiguration) {
        super.onWillLoadRoot(...arguments);
        this.ancestors.inFormController.fetchThreadData = true;
        const isSameThread =
            this.model.root?.resId === nextConfiguration.resId &&
            this.model.root?.resModel === nextConfiguration.resModel;
        if (isSameThread) {
            // not first load
            const { resModel, resId } = this.model.root;
            this.env.bus.trigger("MAIL:RELOAD-THREAD", { model: resModel, id: resId });
        }
    },

    async onWillSaveRecord(record, changes) {
        if (record.resModel === "mail.compose.message") {
            const messageId = record.context.default_message_id;
            if (messageId && changes.attachment_ids?.length === 0 && isHtmlEmpty(changes.body)) {
                const message = this.mailStore?.["mail.message"].get(messageId);
                if (message) {
                    this.dialogService.add(
                        discussComponentRegistry.get("MessageDeleteDialog"),
                        {
                            message,
                            onConfirm: () => {
                                message.onShowDeleteConfirm();
                                void this.action.doAction({
                                    type: "ir.actions.act_window_close",
                                });
                            },
                        },
                        { rootRef: this.rootRef }
                    );
                    return false;
                }
            }
            const doc = createDocumentFragmentFromContent(changes.body);
            const partnerElements = doc.querySelectorAll(
                '[data-oe-model="res.partner"]:not(.o_record_redirect)'
            );
            const partnerIds = Array.from(partnerElements).map((element) =>
                parseInt(element.dataset.oeId)
            );
            if (partnerIds.length) {
                if (changes.partner_ids[0] && changes.partner_ids[0][0] === x2ManyCommands.SET) {
                    partnerIds.push(...changes.partner_ids[0][2]);
                }
                changes.partner_ids.push(...partnerIds.map((pid) => x2ManyCommands.link(pid)));
            }
        }
    },
});
