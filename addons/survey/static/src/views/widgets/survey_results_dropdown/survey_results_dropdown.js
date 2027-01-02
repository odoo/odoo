import { Component, t, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/**
 * Results dropdown of the survey form header.
 * Other modules can add entries by patching the `items` getter. An entry can
 * define `isDisplayed()`; the dropdown is hidden when no entry is displayed.
 */

export class SurveyResultsDropdown extends Component {
    static template = "survey.SurveyResultsDropdown";
    static components = { Dropdown, DropdownItem };

    props = useProps({
        ...standardWidgetProps,
        hideView: t.boolean().optional(),
    });

    get items() {
        return [{
            key: "view",
            label: _t("View"),
            method: "action_result_survey",
            isDisplayed: () => !this.props.hideView && this.props.record.data.answer_done_count > 0,
        }];
    }

    get displayedItems() {
        return this.items.filter((item) => !item.isDisplayed || item.isDisplayed());
    }

    async onItemSelected(item) {
        const record = this.props.record;
        if (!(await record.save())) {
            return;
        }
        await this.env.services.action.doActionButton({
            type: "object",
            name: item.method,
            resModel: record.resModel,
            resId: record.resId,
            context: record.context,
        });
    }
}

export const surveyResultsDropdown = {
    component: SurveyResultsDropdown,
    extractProps: ({ options }) => ({ hideView: Boolean(options.hide_view) }),
};

registry.category("view_widgets").add("survey_results_dropdown", surveyResultsDropdown);
