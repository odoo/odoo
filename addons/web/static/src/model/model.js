import { RPCError } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { Race } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { useEnv, useSubEnv } from "@web/owl2/utils";
import { useSetupAction } from "@web/search/action_hook";
import { SEARCH_KEYS } from "@web/search/with_search/with_search";
import { BannerModel } from "@web/model/banner_model";
import { buildSampleORM } from "./sample_server";

import {
    EventBus,
    onWillStart,
    onWillUnmount,
    proxy,
    signal,
    useOnChange,
    useProps,
    useScope,
} from "@odoo/owl";

/**
 * @typedef {import("@web/env").OdooEnv} OdooEnv
 * @typedef {import("@web/search/search_model").SearchParams} SearchParams
 * @typedef {import("services").ServiceFactories} Services
 *
 * @typedef {{
 *  beforeFirstLoad?: () => any;
 *  getBannerDomain?: (model: Model, searchParams: SearchParams) => any[];
 * }} UseModelOptions
 *
 * @typedef {{
 *  lazy?: boolean;
 *  onLoad?: (searchParams: SearchParams) => any;
 *  getBannerDomain?: (model: Model, searchParams: SearchParams) => any[];
 * }} UseModelWithSampleDataOptions
 */

export class Model {
    static services = [];

    /**
     * @param {OdooEnv} env
     * @param {SearchParams} params
     * @param {Services} services
     */
    constructor(env, params, services) {
        this.env = env;
        this.orm = services.orm;
        this.bus = new EventBus();
        this.isReady = signal(false);
        this._useSampleModel = signal(false);
        this.whenReady = Promise.withResolvers();
        this.whenReady.promise.then(() => {
            this.isReady.set(true);
        });
        this.setup(params, services);
    }

    get useSampleModel() {
        return this._useSampleModel();
    }
    set useSampleModel(value) {
        this._useSampleModel.set(value);
    }

    /**
     * @param {SearchParams} params
     * @param {Services} services
     */
    setup(/* params, services */) {}

    /**
     * @param {Partial<SearchParams>} _params
     */
    async load(_params) {}

    /**
     * This function is meant to be overriden by models that want to implement
     * the sample data feature. It should return true iff the last loaded state
     * actually contains data. If not, another load will be done (if the sample
     * feature is enabled) with the orm service substituted by another using the
     * SampleServer, to have sample data to display instead of an empty screen.
     *
     * @returns {boolean}
     */
    hasData() {
        return true;
    }

    /**
     * This function is meant to be overriden by models that want to combine
     * sample data with real groups that exist on the server.
     *
     * @returns {boolean}
     */
    getGroups() {
        return null;
    }

    notify() {
        this.bus.trigger("update");
    }
}

/**
 * @param {Record<string, unknown>} props
 * @returns {SearchParams}
 */
function getSearchParams(props) {
    const params = {};
    for (const key of SEARCH_KEYS) {
        params[key] = props[key];
    }
    return params;
}

/**
 * Sets `env.bannerModel` when the view has a banner and a control panel, and
 * loads the banner in parallel with each load of the model.
 *
 * @param {Model} model
 * @param {Record<string, unknown>} props
 * @param {UseModelOptions["getBannerDomain"]} [getBannerDomain]
 */
function useBannerModel(model, props, getBannerDomain) {
    const env = useEnv();
    const archInfo = env.config?.bannerArchInfo;
    if (!archInfo || !props.display?.controlPanel) {
        return;
    }
    const bannerModel = new BannerModel(env, archInfo);
    useSubEnv({ bannerModel });
    const load = model.load;
    model.load = async function (params = {}) {
        if (model.orm.isSample) {
            return load.call(this, params);
        }
        const searchParams = { ...getSearchParams(props), ...params };
        const domain = getBannerDomain ? getBannerDomain(model, searchParams) : searchParams.domain;
        if (model.isReady()) {
            bannerModel.load({ domain });
            return load.call(this, params);
        }
        const [result] = await Promise.all([load.call(this, params), bannerModel.load({ domain })]);
        return result;
    };
}

/**
 * @template {typeof Model} T
 * @param {T} ModelClass
 * @param {SearchParams} params
 * @param {UseModelOptions} [options]
 * @returns {InstanceType<T>}
 */
export function useModel(ModelClass, params, options = {}) {
    if (!(ModelClass.prototype instanceof Model)) {
        throw new Error(`the model class should extend Model`);
    }
    const compProps = useProps();
    const env = useEnv();
    const scope = useScope();
    const services = {};
    for (const key of ModelClass.services) {
        services[key] = useService(key);
    }
    services.orm = services.orm || useService("orm");
    const model = new ModelClass(env, params, services);

    const onUpdate = () => scope.render(true);
    model.bus.addEventListener("update", onUpdate);
    onWillUnmount(() => model.bus.removeEventListener("update", onUpdate));
    useSubEnv({ model: proxy(model) });
    useBannerModel(model, compProps, options.getBannerDomain);

    onWillStart(async () => {
        await options.beforeFirstLoad?.();
        await model.load(getSearchParams(compProps));
        model.whenReady.resolve();
    });
    useOnChange(
        () => SEARCH_KEYS.map((key) => compProps[key]),
        async () => {
            await model.load(getSearchParams(compProps));
            // the render is no longer blocked by the load: it already happened
            // with the previous data, so ask for another one.
            if (scope.status === 1 /* mounted */) {
                scope.render(true);
            }
        },
        { initialRun: false }
    );
    return model;
}

/**
 * @template {typeof Model} T
 * @param {T} ModelClass
 * @param {UseModelWithSampleDataOptions} [options]
 * @returns {InstanceType<T>}
 */
export function useModelWithSampleData(ModelClass, params, options = {}) {
    if (!(ModelClass.prototype instanceof Model)) {
        throw new Error(`the model class should extend Model`);
    }
    const compProps = useProps();
    const env = useEnv();
    const scope = useScope();
    const services = {};
    for (const key of ModelClass.services) {
        services[key] = useService(key);
    }
    services.orm = services.orm || useService("orm");

    if (!("isAlive" in params)) {
        params.isAlive = () => !scope.isDestroyed();
    }

    const model = new ModelClass(env, params, services);

    const onUpdate = () => scope.render(true);
    model.bus.addEventListener("update", onUpdate);
    onWillUnmount(() => model.bus.removeEventListener("update", onUpdate));
    useSubEnv({ model: proxy(model) });
    useBannerModel(model, compProps, options.getBannerDomain);

    const lazy =
        options.lazy ??
        (!env.config.isReloadingController && !env.inDialog && !!compProps.display?.controlPanel);

    const globalState = compProps.globalState || {};
    const localState = compProps.state || {};
    let useSampleModel =
        compProps.useSampleModel &&
        (!("useSampleModel" in globalState) || globalState.useSampleModel);
    model.useSampleModel = false;
    const orm = model.orm;
    let sampleORM = localState.sampleORM;

    // Always disable the sample model when `load` is called (can be called by the view itself).
    // Note: the only case where the sample mode should be kept after a load is handled below (see
    // @_load), and in that case, the flag is directly set to true afterwards.
    if (useSampleModel) {
        const originalLoad = model.load;
        model.load = async function () {
            const result = await originalLoad.call(this, ...arguments);
            this.useSampleModel = false;
            return result;
        };
    }

    /**
     * @param {Record<string, unknown>} props
     */
    async function _load(props) {
        const searchParams = getSearchParams(props);
        await model.load(searchParams);
        if (useSampleModel && !model.hasData()) {
            sampleORM ||= buildSampleORM(compProps.resModel, compProps.fields, user);
            // Load data with sampleORM then restore real ORM.
            model.orm = sampleORM;
            await model.load(searchParams);
            model.orm = orm;
            model.useSampleModel = true;
        } else {
            useSampleModel = false;
            model.useSampleModel = useSampleModel;
        }
        model.whenReady.resolve(); // resolve after the first successful load
        if (scope.status === 1 /* mounted */) {
            model.notify();
        }
    }
    const race = new Race();
    const load = (props) => race.add(_load(props));
    onWillStart(() => {
        const prom = load(compProps);
        if (lazy) {
            // in-house error handling as we're out of willStart
            prom.catch((e) => {
                if (e instanceof RPCError) {
                    env.config.historyBack();
                }
                throw e;
            });
        } else {
            return prom;
        }
    });
    useOnChange(
        () => SEARCH_KEYS.map((key) => compProps[key]),
        () => {
            useSampleModel = false;
            load(compProps);
        },
        { initialRun: false }
    );

    useSetupAction({
        getGlobalState() {
            if (compProps.useSampleModel) {
                return { useSampleModel };
            }
        },
        getLocalState: () => ({ sampleORM }),
    });

    return model;
}

export function _makeFieldFromPropertyDefinition(name, definition, relatedPropertyField) {
    return {
        ...definition,
        name,
        propertyName: definition.name,
        relation: definition.comodel,
        relatedPropertyField,
    };
}

export async function addPropertyFieldDefs(orm, resModel, context, fields, groupBy) {
    const proms = [];
    for (const gb of groupBy) {
        if (gb in fields) {
            continue;
        }
        const [fieldName] = gb.split(".");
        const field = fields[fieldName];
        if (field?.type === "properties") {
            proms.push(
                orm
                    .call(resModel, "get_property_definition", [gb], {
                        context,
                    })
                    .then((definition) => {
                        fields[gb] = _makeFieldFromPropertyDefinition(gb, definition, field);
                    })
                    .catch(() => {
                        fields[gb] = _makeFieldFromPropertyDefinition(gb, {}, field);
                    })
            );
        }
    }
    return Promise.all(proms);
}
