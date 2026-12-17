import { Component, useProps, t } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { NewFromTemplateDropdown } from "@web/views/view_components/new_from_template_dropdown";

export class ProjectTemplateDropdown extends Component {
    static template = "project.ProjectTemplateDropdown";
    static components = {
        NewFromTemplateDropdown,
    };

    props = useProps({
        newButtonClasses: t.string().optional(),
        onCreate: t.function(),
        context: t.object(),
        getAdditionalContext: t.function().optional(),
        isDisabled: t.boolean().optional(false),
        availableOffline: t.boolean().optional(false),
    });

    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
        this.projectTemplatesDomain = [["is_template", "=", true]];
    }

    contextPreprocess(templateId) {
        const context = { ...this.props.context };
        if (this.props.getAdditionalContext) {
            Object.assign(context, this.props.getAdditionalContext());
        }
        return context;
    }

    async createProjectFromTemplate(template) {
        const { id: templateId, name: templateName } = template;
        const action = await this.orm.call(
            "project.template.create.wizard",
            "action_open_template_view",
            [],
            {
                context: {
                    ...this.contextPreprocess(templateId),
                    template_id: templateId,
                    template_name: templateName,
                },
            }
        );
        this.action.doAction(action);
    }
}
