import {
    onWillStart,
    Plugin,
    providePlugins,
    signal,
    useConfig,
    useOnChange,
    usePlugin,
    useProps,
} from "@odoo/owl";
import { ORM } from "@web/core/orm_plugin";
import { KeepLast } from "@web/core/utils/concurrency";
import { orderByToString } from "@web/search/utils/order_by";
import { SEARCH_KEYS } from "@web/search/with_search/with_search";
import { toCommands } from "../store/commands";
import { Store } from "../store/store";
import { buildSpecification } from "../views/field_nodes";
import { buildModels } from "./view_models";

/**
 * @typedef {import("../fields/field").FieldNode} FieldNode
 * @typedef {import("./view_models").Specification} Specification
 * @typedef {import("./view_models").RelatedModels} RelatedModels
 *
 * @typedef {{
 *  resModel: string;
 *  specification: Specification;
 *  relatedModels: RelatedModels;
 *  isMonoRecord?: boolean;
 *  resId?: number | false;
 *  limit?: number;
 * }} RelModelParams
 */

/**
 * Loads the records of a view into a record store, and saves them back.
 *
 * A form view shows one record (`isMonoRecord`): the record of `resId`, or a
 * new one when there is none, as `record()`. A list view shows a page of the
 * records that match its search, as `records()`, out of `count()`.
 *
 * The model does not keep field values itself: they live in the store, as
 * signals. Fields read them with `record.name()` and write them with
 * `record.name.set(value)`, and re-render when they change.
 *
 * The store belongs to this view: another view of the same records, with
 * another context or other fields, has its own. Searches and pages load into
 * the same store.
 *
 * It is a plugin: the controller of a view provides it with `useRelModel`, and
 * the components below the controller, such as the fields, get it with
 * `usePlugin(RelModel)`.
 */
export class RelModel extends Plugin {
    orm = usePlugin(ORM);

    setup() {
        /** @type {RelModelParams} */
        const {
            resModel,
            specification,
            relatedModels,
            isMonoRecord = false,
            resId = false,
            limit = 80,
        } = useConfig("relModel");
        this.resModel = resModel;
        this.specification = specification;
        this.isMonoRecord = isMonoRecord;
        this.resId = resId;
        this.store = new Store({ models: buildModels(resModel, specification, relatedModels) });
        /** the record of a form view, a record of the store */
        this.record = signal(null);
        /** the records of the current page of a list view, records of the store */
        this.records = signal([]);
        /** number of records that match the search */
        this.count = signal(0);
        this.offset = signal(0);
        this.limit = signal(limit);
        this.searchParams = { domain: [], context: {}, orderBy: [] };
        // a search that comes back after a newer one is dropped
        this.keepLast = new KeepLast();
    }

    /**
     * Loads the record of a form view, or the first page of a search.
     *
     * @param {{ domain: any[]; context: Record<string, any>; orderBy: any[] }} searchParams
     */
    async load({ domain, context, orderBy }) {
        this.searchParams = { domain, context, orderBy };
        if (this.isMonoRecord) {
            await this.loadRecord();
        } else {
            await this.loadPage(0, this.limit());
        }
    }

    async loadRecord() {
        if (this.resId) {
            const [values] = await this.orm.webRead(this.resModel, [this.resId], {
                specification: this.specification,
                context: this.getContext(),
            });
            this.record.set(this.store.add(this.resModel, values));
        } else {
            this.record.set(
                await this.#createRecord(this.store, this.resModel, this.specification, {
                    context: this.getContext(),
                })
            );
        }
    }

    /**
     * @param {number} offset
     * @param {number} limit
     */
    async loadPage(offset, limit) {
        const { domain, orderBy } = this.searchParams;
        const { length, records } = await this.keepLast.add(
            this.orm.webSearchRead(this.resModel, domain, {
                specification: this.specification,
                offset,
                limit,
                order: orderByToString(orderBy),
                context: this.getContext(),
            })
        );
        this.records.set(this.store.add(this.resModel, records));
        this.count.set(length);
        this.offset.set(offset);
        this.limit.set(limit);
    }

    /**
     * Adds a new record, with its default values, at the end of an x2many field
     * of a record: "Add a line" in the list of the field.
     *
     * @param {any} record
     * @param {FieldNode} node the node of the x2many field, with its list
     * @returns {Promise<any>} the new record
     */
    async addRecord(record, node) {
        const newRecord = await this.#createRecord(
            record.store,
            node.relation,
            buildSpecification(node.list.columns)
        );
        record[node.name].set([...record[node.name](), newRecord]);
        if (node.onChange) {
            // as for a write in a field: the new row is edited without waiting
            // for the onchange
            this.onchange(record, node.name);
        }
        return newRecord;
    }

    /**
     * Saves the changes of a record of the store. A new record is created on
     * the server, and takes the id it gets.
     *
     * @param {any} record
     */
    async save(record) {
        const isNew = this.store.isNew(record);
        // `version` is the last change sent: edits made during the save stay dirty
        const { vals, version } = toCommands(record);
        const [values] = await this.orm.webSave(this.resModel, isNew ? [] : [record.id], vals, {
            specification: this.specification,
            context: this.getContext(),
        });
        if (isNew) {
            this.store.rekey(record, values.id);
            if (record === this.record()) {
                this.resId = values.id;
            }
        }
        this.store.commit(record, version);
        this.store.add(this.resModel, values);
    }

    /**
     * Applies the onchange of a field of a record: the server gets the changes
     * of the record, and gives the values its onchange methods set.
     *
     * @param {any} record
     * @param {string} fieldName the field that changed
     */
    async onchange(record, fieldName) {
        const isNew = this.store.isNew(record);
        const { value } = await this.orm.call(
            this.resModel,
            "onchange",
            [isNew ? [] : [record.id], toCommands(record).vals, [fieldName], this.specification],
            { context: this.getContext() }
        );
        this.store.update(record, fromOnchange(this.store, this.resModel, value));
    }

    /**
     * Drops the changes of a record of the store. The record of a form view
     * that was never saved is replaced by a new empty one.
     *
     * @param {any} record
     */
    discard(record) {
        const isNew = this.store.isNew(record);
        this.store.discard(record);
        if (isNew && record === this.record()) {
            this.record.set(this.store.create(this.resModel));
        }
    }

    /**
     * @param {any} record
     */
    isDirty(record) {
        return this.store.isDirty(record);
    }

    getContext() {
        // binary fields come as their size, not as their content
        return { ...this.searchParams.context, bin_size: true };
    }

    /**
     * Creates a new record in a store, with the default values the server gives
     * it (the first `onchange`).
     *
     * @param {Store} store
     * @param {string} resModel
     * @param {Specification} specification
     * @param {{ context?: Record<string, any> }} [kwargs]
     */
    async #createRecord(store, resModel, specification, kwargs = {}) {
        const { value } = await this.orm.call(
            resModel,
            "onchange",
            [[], {}, [], specification],
            kwargs
        );
        return store.create(resModel, fromOnchange(store, resModel, value));
    }
}

/**
 * Provides a `RelModel` to the current component, the controller of a view,
 * and to the components below it, which get it with `usePlugin(RelModel)`.
 * The model loads the search of the props of the component before its first
 * render, and again when the search changes.
 *
 * @template {typeof RelModel} T
 * @param {T} ModelClass
 * @param {RelModelParams} params
 * @returns {InstanceType<T>}
 */
export function useRelModel(ModelClass, params) {
    providePlugins([ModelClass], { relModel: params });
    const model = usePlugin(ModelClass);
    const props = useProps();
    const load = () => {
        const { domain, context, orderBy } = props;
        return model.load({ domain, context, orderBy });
    };
    onWillStart(load);
    useOnChange(() => SEARCH_KEYS.map((key) => props[key]), load, { initialRun: false });
    return /** @type {InstanceType<T>} */ (model);
}

/**
 * The values of an `onchange` as the store takes them: the x2many commands
 * become the records they create or link.
 *
 * @param {Store} store
 * @param {string} resModel
 * @param {Record<string, any>} values
 * @returns {Record<string, any>}
 */
function fromOnchange(store, resModel, values) {
    const { fieldsByName } = store.model(resModel);
    const result = {};
    for (const [name, value] of Object.entries(values)) {
        const field = fieldsByName[name];
        if (field.type !== "one2many" && field.type !== "many2many") {
            result[name] = value;
            continue;
        }
        result[name] = [];
        for (const [command, id, vals] of value || []) {
            if (command === 0) {
                result[name].push(fromOnchange(store, field.relation, vals));
            } else if (command === 1 || command === 4) {
                result[name].push({ ...fromOnchange(store, field.relation, vals || {}), id });
            }
        }
    }
    return result;
}
