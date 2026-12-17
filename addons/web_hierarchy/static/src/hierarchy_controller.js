import { Component, signal, t, useProps } from "@odoo/owl";

import { useLayoutEffect } from "@web/owl2/utils";
import { useModelWithSampleData } from "@web/model/model";
import { addFieldDependencies, extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";
import { useViewButtons } from "@web/views/view_button/view_button_hook";
import { ActionHelper } from "@web/views/action_helper";

export class HierarchyController extends Component {
    static components = {
        Layout,
        CogMenu,
        SearchBar,
        ActionHelper,
    };
    static template = "web_hierarchy.HierarchyView";

    props = useProps({
        ...standardViewProps,
        Model: t.function(),
        Renderer: t.function(),
        buttonTemplate: t.string(),
        archInfo: t.object(),
    });

    rootRef = signal.ref();

    setup() {
        const { parentFieldName, childFieldName } = this.props.archInfo;
        const { activeFields, fields } = extractFieldsFromArchInfo(
            this.props.archInfo,
            this.props.fields
        );
        const additionalFields = [{ name: parentFieldName }];
        if (childFieldName) {
            additionalFields.push({ name: childFieldName });
        }
        addFieldDependencies(activeFields, fields, additionalFields);
        const modelConfig = this.props.state?.modelState?.config || {};
        this.model = useModelWithSampleData(
            this.props.Model,
            {
                config: modelConfig,
                resModel: this.props.resModel,
                activeFields,
                defaultOrderBy: this.props.archInfo.defaultOrder,
                fields,
                parentFieldName,
                childFieldName,
            },
            {
                lazy:
                    !this.env.config.isReloadingController &&
                    !this.env.inDialog &&
                    !!this.props.display?.controlPanel,
            }
        );
        useViewButtons(this.rootRef, {
            beforeExecuteAction: this.beforeExecuteActionButton.bind(this),
            afterExecuteAction: this.afterExecuteActionButton.bind(this),
            reload: this.model.reload.bind(this.model),
        });
        const { setScrollFromState } = useSetupAction({
            rootRef: this.rootRef,
            getLocalState: () => ({
                modelState: this.model.exportState(),
            }),
        });
        useLayoutEffect(
            (isReady) => {
                if (isReady) {
                    setScrollFromState();
                }
            },
            () => [this.model.isReady()]
        );
        this.searchBarToggler = useSearchBarToggler();
    }

    get displayNoContent() {
        return this.model.isReady() && this.model.resIds.length === 0;
    }

    async openRecord(node, newWindow) {
        const activeIds = this.model.root.resIds;
        this.props.selectRecord(node.resId, { activeIds, newWindow });
    }

    async beforeExecuteActionButton(clickParams) {}

    async afterExecuteActionButton(clickParams) {}
}
