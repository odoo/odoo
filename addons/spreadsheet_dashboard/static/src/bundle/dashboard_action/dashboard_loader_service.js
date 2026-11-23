import { markRaw, proxy } from "@odoo/owl";
import { Model, ModelCreationError } from "@odoo/o-spreadsheet";
import { registry } from "@web/core/registry";
import { OdooDataProvider } from "@spreadsheet/data_sources/odoo_data_provider";
import { createDefaultCurrency } from "@spreadsheet/currency/helpers";
import { _t } from "@web/core/l10n/translation";
import { cookie } from "@web/core/browser/cookie";
import { DashboardSearchModel } from "./dashboard_search_model";
import { rpcBus } from "@web/core/network/rpc";

/**
 * @type {{
 *  NotLoaded: "NotLoaded",
 *  Loading: "Loading",
 *  Loaded: "Loaded",
 *  Error: "Error",
 * }}
 */
export const Status = {
    NotLoaded: "NotLoaded",
    Loading: "Loading",
    Loaded: "Loaded",
    Error: "Error",
};

/**
 * @typedef Dashboard
 * @property {number} id
 * @property {Object} data
 * @property {string} status
 * @property {Model} [model]
 * @property {Error} [error]
 * @property {DashboardSearchModel} searchModel
 * @property {string} [errorMessage] user-facing message, always set when status is Error
 *
 * @typedef DashboardGroupData
 * @property {number} id
 * @property {string} name
 * @property {Array<{id: number, name: string}>} dashboards
 *
 * @typedef DashboardGroup
 * @property {number} id
 * @property {string} name
 * @property {Array<Dashboard>} dashboards
 *
 * @typedef {import("@web/env").OdooEnv} OdooEnv
 *
 * @typedef {import("@web/core/orm_plugin").ORM} ORM
 */

export class DashboardLoader {
    /**
     * @param {OdooEnv} env
     * @param {ORM} orm
     */
    constructor(env, orm, geoJsonService) {
        /** @private */
        this.env = env;
        /** @private */
        this.orm = orm;
        /** @private @type {Array<DashboardGroupData>} */
        this.groups = [];
        /** @private @type {Object<number, Dashboard>} */
        this.dashboards = {};
        this.geoJsonService = geoJsonService;
        this.isInvalidated = false;
    }

    /**
     * Restore the state of the dashboard loader
     * @param {Object} state
     * @param {Array<DashboardGroupData>} state.groups
     * @param {Record<number, Dashboard>} state.dashboards
     * @param {number} state.activeDashboardId
     */
    restoreFromState({ groups, dashboards, activeDashboardId }) {
        this.groups = groups;
        this.dashboards = dashboards;
        this.activeDashboardId = activeDashboardId;

        if (this.isInvalidated) {
            this._markDashboardsStale();
            this.isInvalidated = false;
        }
    }

    _markDashboardsStale() {
        Object.values(this.dashboards).forEach((dashboard) => {
            dashboard.status = Status.NotLoaded;
            delete dashboard.searchModel;
        });
    }

    /**
     * Return data needed to restore a dashboard loader
     */
    getState() {
        return {
            groups: this.groups,
            dashboards: this.dashboards,
            activeDashboardId: this.activeDashboardId,
        };
    }

    async load() {
        const groups = await this._fetchGroups();
        this.groups = groups
            .filter((group) => group.published_dashboard_ids.length)
            .map((group) => ({
                id: group.id,
                name: group.name,
                dashboards: group.published_dashboard_ids,
            }));
        const dashboards = this.groups.map((group) => group.dashboards).flat();
        for (const dashboard of dashboards) {
            this.dashboards[dashboard.id] = {
                data: dashboard,
                status: Status.NotLoaded,
            };
        }
    }

    activateDashboard(dashboardId) {
        this.activeDashboardId = dashboardId;
    }

    /**
     * @returns {Dashboard | undefined}
     */
    getActiveDashboard() {
        if (!this.activeDashboardId) {
            return undefined;
        }
        return this.getDashboard(this.activeDashboardId);
    }

    /**
     * @param {number} dashboardId
     * @returns {Dashboard}
     */
    getDashboard(dashboardId) {
        const dashboard = this._getDashboard(dashboardId);
        if (dashboard.status === Status.NotLoaded) {
            dashboard.promise = this._loadDashboardData(dashboardId);
        }
        return dashboard;
    }

    /**
     * @returns {Array<DashboardGroup>}
     */
    getDashboardGroups() {
        const favoriteDashboards = this._getFavoriteDashboards();
        const dashboardGroups = this.groups.map((section) => ({
            id: section.id,
            name: section.name,
            dashboards: section.dashboards.map((dashboard) => ({
                data: dashboard,
                status: this._getDashboard(dashboard.id).status,
            })),
        }));

        return favoriteDashboards.length
            ? [
                  { id: "favorites", name: _t("FAVORITES"), dashboards: favoriteDashboards },
                  ...dashboardGroups,
              ]
            : dashboardGroups;
    }

    clear() {
        this.groups = [];
        this.dashboards = {};
        this.activeDashboardId = undefined;
    }

    /**
     * @private
     * @returns {Promise<{id: number, name: string, published_dashboard_ids: number[]}[]>}
     */
    async _fetchGroups() {
        const groups = await this.orm.webSearchRead(
            "spreadsheet.dashboard.group",
            [["published_dashboard_ids", "!=", false]],
            { specification: this._getFetchGroupsSpecification() }
        );
        return groups.records;
    }

    _getFetchGroupsSpecification() {
        return {
            name: {},
            published_dashboard_ids: { fields: { name: {}, is_favorite: {} } },
        };
    }

    /**
     * Filters and returns an array of favorite dashboards.
     * @returns {Array<Dashboard>}
     */
    _getFavoriteDashboards() {
        const favoriteDashboards = [];
        this.groups
            .flatMap((group) => group.dashboards)
            .forEach((dashboardData) => {
                if (dashboardData.is_favorite) {
                    favoriteDashboards.push(this._getDashboard(dashboardData.id));
                }
            });

        return favoriteDashboards;
    }

    /**
     * @private
     * @param {number} id
     * @returns {Dashboard}
     */
    _getDashboard(id) {
        if (!this.dashboards[id]) {
            this.dashboards[id] = { status: Status.NotLoaded, id, data: {} };
        }
        return this.dashboards[id];
    }

    /**
     * @private
     * @param {number} dashboardId
     */
    async _loadDashboardData(dashboardId) {
        const dashboard = this._getDashboard(dashboardId);
        dashboard.status = Status.Loading;
        try {
            const result = await this.env.services.http.get(
                `/spreadsheet/dashboard/data/${dashboardId}`
            );
            const { snapshot, revisions, is_sample, translation_namespace } = result;
            dashboard.translationNamespace = translation_namespace;
            const config = this.getModelConfig(result);
            dashboard.model = this._createSpreadsheetModel(snapshot, revisions, config);
            dashboard.status = Status.Loaded;
            dashboard.isSample = is_sample;
            dashboard.searchModel = new DashboardSearchModel(this.env, this.orm, dashboard.model);
            dashboard.searchModel.loadFavoritesForDashboard(dashboardId);
        } catch (error) {
            dashboard.error = error;
            dashboard.status = Status.Error;
            if (error instanceof ModelCreationError) {
                // known error: its message is displayed in the dashboard
                dashboard.errorMessage = error.message;
                return;
            }
            dashboard.errorMessage = _t("An error occured while loading the dashboard");
            throw error;
        }
    }

    /**
     * Activate the first sheet of a model
     *
     * @param {Model} model
     */
    _activateFirstSheet(model) {
        const sheetId = model.getters.getActiveSheetId();
        const firstSheetId = model.getters.getSheetIds()[0];
        if (firstSheetId !== sheetId) {
            model.dispatch("ACTIVATE_SHEET", {
                sheetIdFrom: sheetId,
                sheetIdTo: firstSheetId,
            });
        }
    }

    /**
     * @private
     * @param {object} snapshot
     * @param {object[]} revisions
     * @param {object} [defaultCurrency]
     * @returns {Model}
     */
    _createSpreadsheetModel(snapshot, revisions = [], config) {
        const model = new Model(snapshot, config, revisions);
        this._activateFirstSheet(model);
        config.custom.odooDataProvider.addEventListener("data-source-updated", () =>
            model.dispatch("EVALUATE_CELLS")
        );
        markRaw(model);
        return model;
    }

    getModelConfig(serverResult) {
        const odooDataProvider = new OdooDataProvider(this.env);
        return {
            custom: {
                env: this.env,
                orm: this.orm,
                odooDataProvider,
                translationNamespace: serverResult.translation_namespace,
            },
            mode: "dashboard",
            defaultCurrency: createDefaultCurrency(serverResult.default_currency),
            external: { geoJsonService: this.geoJsonService },
            colorScheme: cookie.get("color_scheme"),
        };
    }
}

const dashboardLoaderService = {
    dependencies: ["orm", "geo_json_service"],
    start(env) {
        const loader = new DashboardLoader(env, env.services.orm, env.services.geo_json_service);
        env.bus.addEventListener("ACTION_MANAGER:UPDATE", () => {
            loader.clear();
        });
        rpcBus.addEventListener("RPC:RESPONSE", async (ev) => {
            const { model, method } = ev.detail.data.params || {};
            if (
                model === "spreadsheet.dashboard.favorite.filters" &&
                ["web_save", "action_archive", "unlink"].includes(method)
            ) {
                loader.isInvalidated = true;
            }
        });
        return proxy(loader);
    },
};

registry.category("services").add("spreadsheet_dashboard_loader", dashboardLoaderService);
