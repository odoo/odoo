import { WithLazyGetterTrap } from "@point_of_sale/lazy_getter";
import { deepImmutable, RAW_SYMBOL } from "./utils";
import { toRaw } from "@odoo/owl";
import { formatDate, formatDateTime } from "@web/core/l10n/dates";
import { getTimeUtil } from "@point_of_sale/utils";

function rawValueConverter(value) {
    if (value instanceof Set) {
        return Array.from(value);
    }
    return value;
}

export class Base extends WithLazyGetterTrap {
    static excludedLazyGetters = ["id", "models"];
    static enableLazyGetters = true;

    constructor({ model, raw }) {
        super({});
        this.model = model;
        this[RAW_SYMBOL] = raw;
    }

    get models() {
        return this.model.models;
    }

    get id() {
        return this[RAW_SYMBOL].id;
    }

    get isSynced() {
        return typeof this.id === "number";
    }

    get raw() {
        return deepImmutable(this[RAW_SYMBOL], "Raw data cannot be modified", rawValueConverter);
    }

    /**
     * Called during instantiation when the instance is fully-populated with field values.
     * This method is called when the instance is created or updated
     * @param {*} _vals
     */
    setup(_vals) {
        this._dirty = !this.isSynced;
        this._initialized = true;
    }

    /**
     *  This method is invoked only during instance creation to preserve the state across updates.
     */
    initState() {}

    /**
     *  Restore state serialized from indexedDB
     */
    restoreState({ _dirty, _removals = [], ...uiState }) {
        this.initState();
        this.uiState = {
            ...this.uiState,
            ...uiState,
        };
        if (_dirty) {
            this._dirty = true;
        }
        this.model.restorePendingRemovals(this, _removals);
    }

    isDirty() {
        return Boolean(this._dirty);
    }

    formatDateOrTime(field, type = "datetime") {
        if (type === "date") {
            return formatDate(this[field]);
        }
        if (type === "time") {
            return getTimeUtil(this[field]);
        }
        return formatDateTime(this[field]);
    }

    isEqual(other) {
        return toRaw(this) === toRaw(other);
    }

    update(vals, opts = {}) {
        return this.model.update(this, vals, opts);
    }

    delete(opts = {}) {
        return this.model.delete(this, opts);
    }

    serializeForORM(opts = {}) {
        return this.model.serializeForORM(this, opts);
    }

    serializeForIndexedDB() {
        return this.model.serializeForIndexedDB(this);
    }

    serializeState() {
        if (!this.uiState && !this.isDirty()) {
            return;
        }
        return {
            ...this.uiState,
            _dirty: this.isDirty(),
            _removals: this.model.getPendingRemovals(this),
        };
    }

    backLink(link) {
        return this.model.backLink(this, link);
    }

    markDirty() {
        if (this.models._loadingData || this._dirty) {
            return;
        }

        this._dirty = true;
        this.model.getParentFields().forEach((field) => {
            this[field.name]?.markDirty?.();
        });
    }

    unmarkDirty() {
        this._dirty = false;
    }
}
