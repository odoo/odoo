import {
    ProductLabelSectionAndNoteListRender,
    ProductLabelSectionAndNoteOne2Many,
    productLabelSectionAndNoteOne2Many,
} from "@account/components/product_label_section_and_note_o2m/product_label_section_and_note_field_o2m";
import { usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ORM, x2ManyCommands } from "@web/core/orm_plugin";
import { registry } from "@web/core/registry";
import { useAsyncComputed } from "@web/core/utils/hooks";
import { getFieldsSpec } from "@web/model/relational_model/utils";
import { useSubEnv } from "@web/owl2/utils";

export class PurchaseOrderLineListRenderer extends ProductLabelSectionAndNoteListRender {
    static recordRowTemplate = "purchase_requisition.PurchaseOrderLineListRenderer.RecordRow";
    static createRowTemplate = "purchase_requisition.PurchaseOrderLineListRenderer.CreateRow";
}

export class PurchaseOrderLineOne2Many extends ProductLabelSectionAndNoteOne2Many {
    static components = {
        ...super.components,
        ListRenderer: PurchaseOrderLineListRenderer,
    };

    orm = usePlugin(ORM);

    setup() {
        super.setup();

        this.sectionTemplates = useAsyncComputed(
            async () => {
                if (!this.canCreate) {
                    return [];
                }
                return this.orm.searchRead(
                    "purchase.section.template",
                    [["company_id", "in", [false, this.props.record.data.company_id.id]]],
                    ["name"],
                    { order: "id desc", limit: 10, load: "" }
                );
            },
            { initial: [] }
        );

        useSubEnv({
            sectionTemplates: this.sectionTemplates,
            onAddSectionTemplate: this.applySectionTemplate.bind(this),
            onSaveSectionTemplate: this.saveSectionTemplate.bind(this),
        });
    }

    /**
     * Append the lines of a section template at the end of the order.
     *
     * @param {number} templateId
     */
    async applySectionTemplate(templateId) {
        const fieldsSpec = getFieldsSpec(
            this.list.activeFields,
            this.list.fields,
            this.list.evalContext,
            { withInvisible: true }
        );
        const orderChanges = {
            order_id: {
                ...(await this.props.record.getChanges()),
                ...(!this.props.record.isNew && { id: this.props.record.resId }),
            },
        };
        const lines = await this.orm.call(
            "purchase.section.template",
            "prepare_order_lines",
            [templateId, orderChanges, fieldsSpec]
        );
        // Start from 10 if there are no existing lines
        const maxSequence = Math.max(9, ...this.list.records.map((record) => record.data.sequence));
        const existingIds = new Set(this.list.records.map((record) => record.id));
        await this.list.applyCommands(
            lines.map(({ values }, index) =>
                x2ManyCommands.create(undefined, { ...values, sequence: maxSequence + index + 1 })
            ),
            { sort: true }
        );
        // Restore the template's quantity and unit, which the product onchange replaced
        const newRecords = this.list.records.filter((record) => !existingIds.has(record.id));
        for (const [index, { product_qty, uom_id }] of lines.entries()) {
            const record = newRecords[index];
            if (product_qty === undefined || !record) {
                continue;
            }
            const changes = {};
            // uom_id is only in the view with the Units of Measure setting
            if ("uom_id" in record.activeFields && record.data.uom_id.id !== uom_id.id) {
                changes.uom_id = uom_id;
            }
            if (record.data.product_qty !== product_qty) {
                changes.product_qty = product_qty;
            }
            if (Object.keys(changes).length) {
                await record.update(changes);
            }
        }
    }

    /**
     * Save a section and the lines under it as a section template. The order is saved first
     * when needed, so the server sees the current lines.
     *
     * @param {Object} record - the section line
     */
    async saveSectionTemplate(record) {
        let sectionRecord = record;
        if (this.props.record.isNew || this.props.record.dirty) {
            const index = this.list.records.indexOf(record);
            if (!(await this.props.record.save())) {
                return;
            }
            sectionRecord = this.list.records[index];
        }
        const template = await this.orm.call("purchase.order.line", "save_section_template", [
            sectionRecord.resId,
        ]);
        const existed = this.sectionTemplates().some((t) => t.id === template.id);
        this.sectionTemplates.refresh();
        this.notificationService.add(
            existed
                ? _t("Section template %s updated", template.name)
                : _t("Section template %s created", template.name),
            { type: "success" }
        );
    }
}

export const purchaseOrderLineOne2Many = {
    ...productLabelSectionAndNoteOne2Many,
    component: PurchaseOrderLineOne2Many,
};

registry.category("fields").add("purchase_order_line_o2m", purchaseOrderLineOne2Many);
