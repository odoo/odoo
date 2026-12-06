import { Component, onWillStart, signal, t, useOnChange, useProps } from "@odoo/owl";
import { Domain } from "@web/core/domain";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import {
    buildM2OFieldDescription,
    extractM2OFieldProps,
    many2OneFieldProps,
} from "@web/views/fields/many2one/many2one_field";
import { computeM2OProps, Many2One } from "@web/views/fields/many2one/many2one";
import {
    Many2ManyTagsField,
    many2ManyTagsField,
} from "@web/views/fields/many2many_tags/many2many_tags_field";

const badgeFields = registry.category("work_entry_type_badge_fields");
badgeFields.add("display_code", { name: "display_code", type: "char" });
badgeFields.add("color", { name: "color", type: "integer" });
badgeFields.add("display_name", { name: "display_name", type: "char" });
const badgeDependencies = () => badgeFields.getAll();

//List View Widget
export class WorkEntryTypeBadgeField extends Component {
    static template = "hr_work_entry.WorkEntryTypeBadgeField";
    props = useProps(standardFieldProps);
}

export const workEntryTypeBadgeField = {
    component: WorkEntryTypeBadgeField,
    fieldDependencies: badgeDependencies,
};
registry.category("fields").add("work_entry_type_badge", workEntryTypeBadgeField);

//Form View M2O Widget
export class Many2OneWorkEntryTypeField extends Component {
    static template = "hr_work_entry.Many2OneWorkEntryTypeField";
    static components = {
        Many2One,
    };
    props = useProps({
        ...many2OneFieldProps,
        defaultDomain: t.array().optional(),
    });

    setup() {
        this.orm = useService("orm");
        this.defaultName = signal("");
        onWillStart(() => this.loadDefaultName());
        useOnChange(
            () => [this.props.defaultDomain && JSON.stringify(this.defaultTypeDomain)],
            () => this.loadDefaultName()
        );
    }

    get defaultTypeDomain() {
        return Domain.and([
            computeM2OProps(this.props).domain(),
            this.props.defaultDomain,
        ]).toList();
    }

    async loadDefaultName() {
        if (!this.props.defaultDomain) {
            this.defaultName.set("");
            return;
        }
        const [workEntryType] = await this.orm
            .cache()
            .searchRead(
                this.props.record.fields[this.props.name].relation,
                this.defaultTypeDomain,
                ["display_name"],
                { limit: 1 }
            );
        this.defaultName.set(workEntryType?.display_name || "");
    }

    get m2oProps() {
        const props = {
            ...computeM2OProps(this.props),
            specification: Object.fromEntries(
                badgeFields.getAll().map(({ name }) => [name, {}])
            ),
        };
        if (!props.value && this.defaultName()) {
            props.placeholder = this.defaultName();
        }
        return props;
    }

    get workEntryTypeData() {
        return this.props.record.data[this.props.name];
    }
}

const many2OneWorkEntryTypeFieldDescription = buildM2OFieldDescription(Many2OneWorkEntryTypeField);

export const many2OneWorkEntryTypeField = {
    ...many2OneWorkEntryTypeFieldDescription,
    supportedOptions: [
        ...many2OneWorkEntryTypeFieldDescription.supportedOptions,
        {
            label: _t("Default time type domain"),
            name: "default_domain",
            type: "string",
            help: _t("Time type used when the field is empty: the first one matching this domain and the domain of the field. Its name is shown as placeholder."),
        },
    ],
    extractProps: (staticInfo, dynamicInfo) => ({
        ...extractM2OFieldProps(staticInfo, dynamicInfo),
        defaultDomain: staticInfo.options.default_domain,
    }),
    relatedFields: badgeDependencies,
};

registry.category("fields").add("many2one_work_entry_type", many2OneWorkEntryTypeField);

//Form View M2M Widget
export class Many2ManyWorkEntryTypeTagsField extends Many2ManyTagsField {
    static template = "hr_work_entry.Many2ManyWorkEntryTypeTagsField";
}

export const many2ManyWorkEntryTypeTagsField = {
    ...many2ManyTagsField,
    component: Many2ManyWorkEntryTypeTagsField,
    additionalClasses: [...(many2ManyTagsField.additionalClasses || []), "o_field_many2many_tags"],
};

registry.category("fields").add("many2many_work_entry_type_tags", many2ManyWorkEntryTypeTagsField);
