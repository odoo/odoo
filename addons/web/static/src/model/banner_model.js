import { signal, usePlugin } from "@odoo/owl";
import { ORM } from "@web/core/orm_plugin";

export class BannerModel {
    constructor(env, archInfo) {
        this.env = env;
        this.archInfo = archInfo;
        this.orm = usePlugin(ORM);
        this._data = signal({});
        this._config = signal({});
        this._loadId = 0;
    }

    get data() {
        return this._data();
    }

    get config() {
        return this._config();
    }

    setData(data) {
        this._data.set({ ...this._data(), ...data });
    }

    /**
     * @param {Object} [params] `domain` and keyword arguments of the data
     *   method, added to the ones given by the previous calls
     */
    async load(params) {
        this._config.set({ ...this._config(), ...params });
        if (!this.archInfo.dataMethod) {
            return;
        }
        const { context, resModel } = this.env.searchModel;
        const { domain, ...kwargs } = this.config;
        const loadId = ++this._loadId;
        const cache = {
            type: "disk",
            update: "always",
            callback: (result, hasChanged) => {
                if (hasChanged && loadId === this._loadId) {
                    this._data.set(result);
                }
            },
        };
        const data = await this.orm
            .cache(cache)
            .call(resModel, this.archInfo.dataMethod, [domain], { context, ...kwargs });
        if (loadId === this._loadId) {
            this._data.set(data);
        }
    }
}
