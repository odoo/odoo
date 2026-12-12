import { Component, signal, useListener, useProps, useScope } from "@odoo/owl";

import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";
import { useViewButtons } from "@web/views/view_button/view_button_hook";
import { useView } from "@web/views/view_plugin";
import { ActionHelper } from "@web/views/action_helper";

export class HierarchyController extends Component {
    static components = {
        Layout,
        CogMenu,
        SearchBar,
        ActionHelper,
    };
    static template = "web_hierarchy.HierarchyView";

    props = useProps(standardViewProps);
    /** @type {import("./hierarchy_view").HierarchyViewPlugin} */
    view = /** @type {any} */ (useView());

    rootRef = signal.ref();

    setup() {
        /** @type {import("./hierarchy_model").HierarchyModel} */
        this.model = /** @type {any} */ (this.view.model);
        const scope = useScope();
        useListener(this.model.bus, "update", () => scope.render(true));
        useViewButtons(this.rootRef, {
            beforeExecuteAction: this.beforeExecuteActionButton.bind(this),
            afterExecuteAction: this.afterExecuteActionButton.bind(this),
            reload: this.model.reload.bind(this.model),
        });
        useSetupAction({
            rootRef: this.rootRef,
            getLocalState: () => ({
                modelState: this.model.exportState(),
            }),
        });
        this.searchBarToggler = useSearchBarToggler();
    }
    get displayNoContent() {
        return this.model.resIds.length === 0;
    }

    async openRecord(node, newWindow) {
        const activeIds = this.model.root.resIds;
        this.props.selectRecord(node.resId, { activeIds, newWindow });
    }

    async beforeExecuteActionButton(clickParams) {}

    async afterExecuteActionButton(clickParams) {}
}
