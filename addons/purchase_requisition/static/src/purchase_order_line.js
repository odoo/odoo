import {
    ProductLabelSectionAndNoteListRender,
    ProductLabelSectionAndNoteOne2Many,
    productLabelSectionAndNoteOne2Many
} from "@account/components/product_label_section_and_note_o2m/product_label_section_and_note_field_o2m";
import { useSubEnv } from "@odoo/owl"
import { registry } from "@web/core/registry";
import { ORM } from "@web/core/orm_plugin";
import { usePlugin } from "@odoo/owl";
import { useAsyncComputed } from "@web/core/utils/hooks";

export class PurchaseSectionAndNoteListRenderer extends ProductLabelSectionAndNoteListRender {
    static recordRowTemplate = "purchase_requisition.PurchaseOrderLineListRenderer.RecordRow";
    static createRowTemplate = "purchase_requisition.PurchaseOrderLineListRenderer.CreateRow";

    setup() {
        super.setup()
        console.log("PR renderer")
    }
}

export class PurchaseOrderLineOne2Many extends ProductLabelSectionAndNoteOne2Many {
    static components = {
        ...super.components,
        ListRenderer: PurchaseSectionAndNoteListRenderer,
    };

    orm = usePlugin(ORM);

    setup() {
        super.setup()
        console.log("blalbal")

        this.sectionTemplates = useAsyncComputed(
            async () => this.orm.searchRead(
                "purchase.section.template",
                [],
                ["name"],
                { order: "id desc", limit: 10, load: "" }
            ),
            { initial: [] }
        );

        useSubEnv({
            onSaveSectionTemplate: this.saveSectionTemplate.bind(this),
            onAddTemplateLines: this.addTemplateLines.bind(this),
            sectionTemplates: this.sectionTemplates,
        });
    }

    async saveSectionTemplate(record) {
        const template = await this.orm.call("purchase.order.line", "save_section_template", [
            record.resId,
        ]);
        this.sectionTemplates.refresh();
    }

    async addTemplateLines(templateId) {
        console.log("adding template lines....")
        console.log(templateId)
        await this.list.addNewRecord({
            context: { default_name: "Dummy line", default_product_qty: 2 },
            mode: "readonly",
        });
        // const lines = await this.orm.call(
        //     "purchase.section.template",
        //     "prepare_order_lines",
        //     [templateId]
        // );
        // console.log(lines)
    }
}

export const PurchaseProductLabelSectionAndNoteOne2Many = {
    ...productLabelSectionAndNoteOne2Many,
    component: PurchaseOrderLineOne2Many,
};


registry
    .category("fields")
    .add("purchase_product_label_section_and_note_field_o2m", PurchaseProductLabelSectionAndNoteOne2Many);
