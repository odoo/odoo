import { builderSelectProps, useBuilderSelect, builderSelectComponents } from "./builder_select";
import { BuilderNumberInput, builderNumberInputProps } from "./builder_number_input";
import { Component, useProps, t, onMounted, signal, usePlugin } from "@odoo/owl";
import { useBus } from "@web/core/utils/hooks";
import { DependencyManager } from "@html_builder/core/dependency_manager";

export class BuilderNumberSelect extends Component {
    static components = {
        ...builderSelectComponents,
        BuilderNumberInput,
    };
    static template = "html_builder.BuilderNumberSelect";

    props = useProps(builderSelectProps);
    // All basic builder component props are available to the inner builder
    // select. We only provide one action for the input: `inputAction`, which
    // can be either a core action or a custom action [extending a core one].
    numberInputProps = useProps({
        ...builderNumberInputProps,
        inputAction: t.string().optional(),
        inputActionParam: t.any().optional(),
        allowIncrement: t.boolean().optional(false),
    });

    setup() {
        this.customMode = signal(true);
        this.autofocusInput = false;

        let customInputActions = [];
        const getAction = this.env.editor.shared.builderActions.getAction;
        const dependencyManager = usePlugin(DependencyManager);

        const customInputContext = {
            addCustomInputConfig: (actions) => {
                customInputActions = actions;
            },
            cleanCustomInput: (isPreviewing) => {
                const proms = [];
                for (const { actionId, actionParam } of customInputActions) {
                    for (const editingElement of this.env.getEditingElements()) {
                        proms.push(
                            getAction(actionId).clean?.({
                                isPreviewing,
                                editingElement,
                                params: actionParam,
                                dependencyManager,
                            })
                        );
                    }
                }
                return Promise.all(proms);
            },
        };
        const { builderSelectLabel, buttonRef, contentRef, dropdown, rootRef } = useBuilderSelect(
            this.props,
            { extraContext: customInputContext }
        );
        Object.assign(this, { builderSelectLabel, buttonRef, contentRef, dropdown, rootRef });
        this.getSelectableState = this.env.selectableContext.getSelectableState;

        // Avoid opening an empty menu.
        const defaultOpen = this.dropdown.open.bind(this.dropdown);
        this.dropdown.open = () => {
            if (this.env.selectableContext.items.length) {
                defaultOpen();
            }
        };

        // To prevent the dropdown from closing in certain situations (e.g.
        // clicking on the "custom value" input should keep the selection items
        // available), we need to patch the default close behavior.
        const defaultClose = this.dropdown.close.bind(this.dropdown);
        this.dropdown.close = () => {
            if (!this.preventCloseOnInputClick) {
                // Clicking away with a selected option in "custom mode" should
                // show the selection label again instead of the custom input.
                if (this.customMode() && this.isSelectableItemEnabled()) {
                    this.customMode.set(false);
                }
                defaultClose();
            }
            this.preventCloseOnInputClick = false;
        };

        onMounted(() => {
            // Wait for child select items to register so the applied preset is
            // known.
            this.customMode.set(!this.isSelectableItemEnabled());
        });

        useBus(this.env.editorBus, "DOM_UPDATED", () => {
            this.customMode.set(!this.isSelectableItemEnabled());
        });
    }

    onInputClick() {
        if (this.dropdown.isOpen) {
            this.preventCloseOnInputClick = true;
        }
    }

    onLabelClick() {
        if (!this.autofocusInput) {
            this.autofocusInput = true;
        }
        this.customMode.set(true);
    }

    isSelectableItemEnabled() {
        return this.getSelectableState().currentSelectedItem?.isApplied();
    }

    get currentLabel() {
        // Provides the label text to use as the selection's input value.
        return new DOMParser()
            .parseFromString(this.builderSelectLabel(), "text/html")
            .body.textContent?.trim();
    }
}
