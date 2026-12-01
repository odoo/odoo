import { signal } from "@odoo/owl";
import { evaluateExpr } from "@web/core/py_js/py";
import { Model } from "@web/model/model";

export class BannerModel extends Model {
    setup({ archInfo }) {
        this.archInfo = archInfo;
        this._data = signal({});
        this._params = signal({});
        this._config = {};
        this._loadId = 0;
        this._params.set(this._evaluateParams());
    }

    get config() {
        return this._config;
    }

    get data() {
        return this._data();
    }

    get params() {
        return this._params();
    }

    setData(data) {
        this._data.set({ ...this._data(), ...data });
    }

    /**
     * @param {Object} [params] new values of the parameters of the data method,
     *   they take precedence over the ones of the arch
     */
    async load(params) {
        Object.assign(this._config, params);
        const { context, domain, resModel } = this.env.searchModel;
        const loadId = ++this._loadId;
        this._params.set(this._evaluateParams());
        const cache = {
            type: "disk",
            update: "always",
            callback: (result, hasChanged) => {
                if (hasChanged && loadId === this._loadId) {
                    this._data.set(result);
                }
            },
        };
        this._data.set(
            await this.orm.cache(cache).call(resModel, this.archInfo.dataMethod, [domain], {
                context,
                ...this.params,
            })
        );
    }

    _evaluateParams() {
        const { params } = this.archInfo;
        return {
            ...(params && evaluateExpr(params, { model: this.env.model })),
            ...this._config,
        };
    }
}
