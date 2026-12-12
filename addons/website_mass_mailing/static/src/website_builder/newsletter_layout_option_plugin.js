import { before } from "@html_builder/utils/option_sequence";
import { NEWSLETTER_SELECT } from "@website_mass_mailing/website_builder/newsletter_subscribe_common_option_plugin";
import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { withSequence } from "@html_editor/utils/resource";
import { BuilderAction } from "@html_builder/core/builder_action";
import { BaseOptionComponent } from "@html_builder/core/utils";

export class NewsletterLayoutOption extends BaseOptionComponent {
    static template = "website_mass_mailing.NewsletterLayoutOption";
    static selector = ".s_newsletter_block";
    static applyTo = ":scope > .container, :scope > .container-fluid, :scope > .o_container_small";
}

export class NewsletterLayoutOptionPlugin extends Plugin {
    static id = "newsletterLayoutOptionPlugin";
    static dependencies = ["builderActions", "history"];
    static shared = ["getEditedTemplate", "saveEditedTemplate"];

    resources = {
        builder_options: [withSequence(before(NEWSLETTER_SELECT),NewsletterLayoutOption)],
        builder_actions: {
            SelectNewsletterTemplateAction
        },
        post_undo_handlers: (revertedStep) => this.restoreEditedTemplate(revertedStep, "before"),
        post_redo_handlers: (revertedStep) => this.restoreEditedTemplate(revertedStep, "after"),
    };

    setup() {
        this.editedTemplates = new WeakMap();
    }

    getEditedTemplate(blockEl, template) {
        return this.editedTemplates.get(blockEl)?.[template];
    }

    saveEditedTemplate(blockEl, template, els) {
        if (!this.editedTemplates.has(blockEl)) {
            this.editedTemplates.set(blockEl, {});
        }
        const editedTemplates = this.editedTemplates.get(blockEl);
        this.dependencies.history.setStepExtra("newsletterEditedTemplate", {
            blockEl,
            template,
            before: editedTemplates[template],
            after: els,
        });
        editedTemplates[template] = els;
    }

    restoreEditedTemplate(revertedStep, state) {
        const info = revertedStep?.extraStepInfos.newsletterEditedTemplate;
        if (info) {
            this.editedTemplates.get(info.blockEl)[info.template] = info[state];
        }
    }
}
export class SelectNewsletterTemplateAction extends BuilderAction {
    static id = "selectNewsletterTemplate";
    static dependencies = ["builderActions", "newsletterLayoutOptionPlugin"];
    setup() {
        this.getAction = this.dependencies.builderActions.getAction;
    }
    async prepare({ actionParam }) {
        await this.getAction("selectTemplate").prepare({ actionParam: actionParam });
    }
    isApplied({ editingElement, params: { attribute } }) {
        const parentEl = editingElement.parentElement;
        return (
            (!parentEl.dataset.newsletterTemplate && attribute === "email") ||
            parentEl.dataset.newsletterTemplate === attribute
        );
    }
    apply(action) {
        if (this.isApplied(action)) {
            return;
        }
        const { editingElement, params } = action;
        const parentEl = editingElement.parentElement;
        const editedEls = this.dependencies.newsletterLayoutOptionPlugin.getEditedTemplate(
            parentEl,
            params.attribute
        );
        if (editedEls) {
            editingElement.replaceChildren(...editedEls.map((el) => el.cloneNode(true)));
        } else {
            this.getAction("selectTemplate").apply(action);
        }
        parentEl.dataset.newsletterTemplate = params.attribute;
    }
    clean({ editingElement, isPreviewing, nextAction }) {
        const parentEl = editingElement.parentElement;
        const template = parentEl.dataset.newsletterTemplate || "email";
        if (isPreviewing || nextAction?.params?.attribute === template) {
            return;
        }
        this.dependencies.newsletterLayoutOptionPlugin.saveEditedTemplate(
            parentEl,
            template,
            [...editingElement.children].map((el) => el.cloneNode(true))
        );
    }
}
registry
    .category("website-plugins")
    .add(NewsletterLayoutOptionPlugin.id, NewsletterLayoutOptionPlugin);
