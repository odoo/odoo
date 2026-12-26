import { Component, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { registry } from "@web/core/registry";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";

class VariantConfirmationDialog extends Component {
    static template = "product.variantConfirmationDialog";
    static components = { Dialog };

    props = useProps({
        variantNames: t.array(),
        confirm: t.function(),
        close: t.function(),
    });

    variantName = signal(0);

    save() {
        this.props.confirm(this.variantName());
        this.props.close();
    }

    close() {
        this.props.close();
    }
}

export class ProductTemplateFormController extends FormController {
    async onWillSaveRecord(record) {
        if (
            record.data.attribute_line_ids.resIds.length ||
            this.getNumberOfVariants(record) === 1
        ) {
            return;
        }
        const [variants, variantNames] = this.getVariants(record);
        const variantIndex = await new Promise((resolve) => {
            this.dialogService.add(
                VariantConfirmationDialog,
                { variantNames, confirm: resolve },
                { onClose: () => resolve(false) }
            );
        });
        if (variantIndex === false) {
            return false;
        }
        this.variantSelected = variantIndex < 0 ? false : variants[variantIndex];
        return true;
    }

    async onRecordSaved(record) {
        if (!this.variantSelected) {
            return;
        }
        const attributes = Object.fromEntries(
            this.variantSelected.map(({ attribute, value }) => [
                attribute.data.attribute_id.id,
                value.resId,
            ])
        );
        await this.orm.call("product.template", "replace_variant_with_original_product", [
            record.resId,
            attributes,
        ]);
        this.variantSelected = false;
    }

    getNumberOfVariants(record) {
        let number = 1;
        for (const attribute of record.data.attribute_line_ids.records) {
            number *= attribute.data.value_ids.records.length || 1;
        }
        return number;
    }

    getVariants(record) {
        let variants = [[]];
        for (const attribute of record.data.attribute_line_ids.records) {
            const values = attribute.data.value_ids.records;
            if (!values.length) {
                continue;
            }
            const newVariants = [];
            for (const variant of variants) {
                newVariants.push(...values.map((value) => [...variant, { attribute, value }]));
            }
            variants = newVariants;
        }
        const variantNames = variants.map(
            (variant) =>
                `${record.data.display_name} (${variant
                    .map((attributeLine) => attributeLine.value.data.display_name)
                    .join(", ")})`
        );
        return [variants, variantNames];
    }
}

export const productTemplateFormView = {
    ...formView,
    Controller: ProductTemplateFormController,
};

registry.category("views").add("product_template_form_view", productTemplateFormView);
