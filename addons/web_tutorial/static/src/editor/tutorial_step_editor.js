import { Component, computed, markup, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { MAIN_PLUGINS, NO_EMBEDDED_COMPONENTS_FALLBACK_PLUGINS } from "@html_editor/plugin_sets";
import { Wysiwyg } from "@html_editor/wysiwyg";

/** The elements a step can be anchored to, with their types */
export class TutorialElementList extends Component {
    static template = "web_tutorial.TutorialElementList";

    props = useProps({
        /** The elements, as { key, label, typeLabel } */
        options: t.array(),
        selectedKey: t.string(),
        onHover: t.function(),
        onSelect: t.function(),
        close: t.function(),
    });
}

/** Edits the active step of the tutorial editor in the bubble: its kind, its element, its message */
export class TutorialStepEditor extends Component {
    static components = { Wysiwyg };
    static template = "web_tutorial.TutorialStepEditor";

    props = useProps({
        /** The message, once the editor mounted */
        content: t.any(),
        /** The element the step is anchored to, as "type:name" */
        anchorKey: t.string(),
        /** The elements of the view, as { key, label, typeLabel } */
        anchorOptions: t.array(),
        kind: t.string(),
        kinds: t.array(),
        /** Changes when another step is edited */
        messageKey: t.number(),
        /** Whether the step only shows its message, the user going on with Next */
        skippable: t.boolean(),
        tutorialId: t.or([t.number(), t.literal(false)]),
        onAnchorChange: t.function(),
        onAnchorHover: t.function(),
        onKindChange: t.function(),
        onMessageChange: t.function(),
        onSkippableChange: t.function(),
    });

    #messageEditor = null;

    /** The dropdown of the elements, above the editor overlay */
    anchorList = usePopover(TutorialElementList, {
        animation: false,
        arrow: false,
        popoverClass: "o_tutorial_step_editor_elements o-dropdown--menu dropdown-menu mx-0 py-1",
        position: "bottom-fit",
        sequence: 100000,
        setActiveElement: false,
        shrink: true,
        onClose: () => this.props.onAnchorHover(null),
    });

    anchorOption = computed(() =>
        this.props.anchorOptions.find(({ key }) => key === this.props.anchorKey)
    );
    /** Whether the step can only show its message: anchored, but not to a field or a menu */
    canBeInformative = computed(
        () => this.props.kind === "anchor" && !this.props.anchorKey.startsWith("field:")
    );

    toggleAnchorList(ev) {
        if (this.anchorList.isOpen()) {
            this.anchorList.close();
            return;
        }
        this.anchorList.open(ev.currentTarget, {
            options: this.props.anchorOptions,
            selectedKey: this.props.anchorKey,
            onHover: (key) => this.props.onAnchorHover(key),
            onSelect: (key) => {
                this.anchorList.close();
                this.props.onAnchorChange(key);
            },
        });
    }

    getMessageEditorConfig() {
        return {
            content: this.props.content,
            Plugins: [...MAIN_PLUGINS, ...NO_EMBEDDED_COMPONENTS_FALLBACK_PLUGINS],
            placeholder: _t("What should the user do?"),
            getRecordInfo: () => ({ resModel: "web_tutorial.tutorial", resId: this.props.tutorialId }),
            classList: ["o_tutorial_step_editor_editable", "form-control", "overflow-auto"],
            // markup: editor content is trusted
            onChange: () => this.props.onMessageChange(markup(this.#messageEditor.getContent())),
        };
    }

    onMessageEditorLoad(editor) {
        this.#messageEditor = editor;
    }
}
