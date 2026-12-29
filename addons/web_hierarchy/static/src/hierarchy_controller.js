import { Component, signal, t, useProps, proxy, computed } from "@odoo/owl";

import { useModelWithSampleData } from "@web/model/model";
import { addFieldDependencies, extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { useSetupAction } from "@web/search/action_hook";
import { useService } from "@web/core/utils/hooks";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";
import { useViewButtons } from "@web/views/view_button/view_button_hook";
import { ActionHelper } from "@web/views/action_helper";

import { HierarchyPager } from "./hierarchy_pager";
import { usePager } from "@web/search/pager_hook";

export class HierarchyController extends Component {
    static components = {
        Layout,
        CogMenu,
        SearchBar,
        ActionHelper,
        HierarchyPager,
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

    displayNoContent = computed(() => this.model.isReady() && this.model.root?.count === 0);
    pagerUpdateTotal = computed(() => this.model.root.hasLimitedCount ? () => this.model.root.fetchCount() : undefined);

    setup() {
        const { parentFieldName } = this.props.archInfo;
        const { activeFields, fields } = extractFieldsFromArchInfo(this.props.archInfo.cardArchInfo, this.props.fields);
        const additionalFields = [{ name: "display_name" }];
        addFieldDependencies(activeFields, fields, additionalFields);
        const modelConfig = this.props.state?.modelState?.config || {};
        this.model = proxy(useModelWithSampleData(this.props.Model, {
            config: {
                ...modelConfig,
                resModel: this.props.resModel,
                activeFields,
                fields,
            },
            parentFieldName,
        }));
        usePager(() => ({
            offset: this.model.root.offset,
            limit: this.model.root.limit,
            total: this.model.root.count,
            loaded: this.model.root.records.length,
            truncated: this.model.root.truncated,
            updateTotal: this.pagerUpdateTotal(),
            onUpdate: ({ offset, limit }) => this.model.root.load({ offset, limit }),
        }), HierarchyPager);
        useViewButtons(this.rootRef, {
            reload: this.model.load.bind(this.model),
        });
        useSetupAction({
            rootRef: this.rootRef,
            getLocalState: () => ({
                modelState: this.model.exportState(),
            }),
        });
        this.searchBarToggler = useSearchBarToggler();
        this.uiService = useService("ui");
    }

    openRecord(record, newWindow) {
        const activeIds = this.model.root.records.map((record) => record.resId);
        this.props.selectRecord(record.resId, { activeIds, newWindow });
    }

    async onClickCreate(_ev, newWindow) {
        return this.props.createRecord(newWindow);
    }

}
