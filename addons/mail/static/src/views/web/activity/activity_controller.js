import { _t } from "@web/core/l10n/translation";

import { Component, proxy, useListener, usePlugin, useProps, useScope } from "@odoo/owl";

import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { usePager } from "@web/search/pager_hook";
import { standardViewProps } from "@web/views/standard_view_props";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { useView } from "@web/views/view_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class ActivityController extends Component {
    static components = { Layout, SearchBar, CogMenu };
    props = useProps(standardViewProps);
    static template = "mail.ActivityController";
    /** @type {import("./activity_view").ActivityViewPlugin} */
    view = /** @type {any} */ (useView());

    setup() {
        this.archInfo = this.view.archInfo();
        /** @type {import("./activity_model").ActivityModel} */
        this.model = proxy(/** @type {any} */ (this.view.model));
        const scope = useScope();
        useListener(this.view.model.bus, "update", () => scope.render(true));

        this.dialog = usePlugin(DialogPlugin);
        this.action = usePlugin(ActionPlugin);
        this.store = useService("mail.store");
        this.ui = usePlugin(UIPlugin);
        usePager(() => {
            const { count, hasLimitedCount, limit, offset } = this.model.root;
            return {
                offset: offset,
                limit: limit,
                total: count,
                onUpdate: async (params) => {
                    // Ensure that only (active) records with at least one activity, "done" (archived) or not, are fetched.
                    // We don't use active_test=false in the context because otherwise we would also get archived records.
                    params.domain = [
                        ...(this.model.originalDomain || []),
                        ["activity_ids.active", "in", [true, false]],
                    ];
                    await Promise.all([
                        this.model.root.load(params),
                        this.model.fetchActivityData(params),
                    ]);
                },
                updateTotal: hasLimitedCount ? () => this.model.root.fetchCount() : undefined,
            };
        });
    }

    getSearchProps() {
        const { comparision, context, domain, groupBy, orderBy } = this.env.searchModel;
        return { comparision, context, domain, groupBy, orderBy };
    }

    get getSelectCreateDialogProps() {
        return {
            resModel: this.props.resModel,
            searchViewId: this.env.searchModel.searchViewId,
            domain: this.model.originalDomain,
            title: _t("Search: %s", this.archInfo.title),
            multiSelect: false,
            context: this.props.context,
            noCreate: this.props.context?.create === false,
            onSelected: async (resIds) => {
                await this.store.scheduleActivity(this.props.resModel, resIds);
            },
        };
    }

    scheduleActivity() {
        this.dialog.add(SelectCreateDialog, this.getSelectCreateDialogProps, {
            onClose: () => this.model.load(this.getSearchProps()),
        });
    }

    async scheduleActivityOnCell(resId, activityTypeId) {
        await this.store.scheduleActivity(this.props.resModel, [resId], activityTypeId);
        await this.model.load(this.getSearchProps());
    }

    sendMailTemplate(templateID, activityTypeID) {
        const groupedActivities = this.model.activityData.grouped_activities;
        const resIds = [];
        for (const resId in groupedActivities) {
            const activityByType = groupedActivities[resId];
            const activity = activityByType[activityTypeID];
            if (activity) {
                resIds.push(parseInt(resId));
            }
        }
        this.model.orm.call(this.props.resModel, "activity_send_mail", [resIds, templateID], {});
    }

    async openRecord(record, { newWindow } = {}) {
        const activeIds = this.model.root.records.map((datapoint) => datapoint.resId);
        this.props.selectRecord(record.resId, { activeIds, newWindow });
    }

    get rendererProps() {
        return {
            activityTypes: this.model.activityData.activity_types,
            activityResIds: this.model.activityData.activity_res_ids,
            fields: this.model.root.fields,
            records: this.model.root.records,
            resModel: this.props.resModel,
            archInfo: this.archInfo,
            groupedActivities: this.model.activityData.grouped_activities,
            scheduleActivity: this.scheduleActivity.bind(this),
            onReloadData: () => this.model.load(this.getSearchProps()),
            onEmptyCell: this.scheduleActivityOnCell.bind(this),
            onSendMailTemplate: this.sendMailTemplate.bind(this),
            openRecord: this.openRecord.bind(this),
        };
    }
}
