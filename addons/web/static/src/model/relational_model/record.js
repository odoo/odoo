import { markRaw, markup, toRaw } from "@odoo/owl";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { omit, pick } from "@web/core/utils/objects";
import { DataPoint } from "./datapoint";
import { FetchRecordError } from "./errors";
import { Operation } from "./operation";
import {
    composeChanges,
    createPropertyActiveField,
    getBasicEvalContext,
    getFieldContext,
    getFieldsSpec,
    getOfflineDisplayName,
    getScheduleORMExtras,
    parseServerValue,
} from "./utils";

/**
 * Redefine default 'Record' type
 * TODO: rename 'Record' to 'RelationalRecord'?
 * @template {keyof any} K
 * @template T
 * @typedef {{ [P in K]: T }} RecordType
 */

/**
 * @typedef {{
 *  currentValues?: RecordType<string, unknown>;
 *  orderBys?: RecordType<string, unknown>;
 *  withInvisible?: boolean;
 *  withReadonly?: boolean;
 * }} FieldSpecifications
 *
 * @typedef {"edit" | "readonly"} Mode
 */

export class Record extends DataPoint {
    static type = "Record";

    /**
     * @type {typeof DataPoint.prototype.setup<{
     *  group?: import("./group").Group;
     *  manuallyAdded?: boolean;
     *  onUpdate?: () => unknown;
     *  parentRecord?: Record;
     *  virtualId?: string;
     * }>}
     */
    setup(_config, data, options = {}) {
        /** set only when the record comes from a grouped list */
        this.group = options.group;
        this._manuallyAdded = options.manuallyAdded === true;
        this._onUpdate = options.onUpdate || (() => {});
        this._parentRecord = options.parentRecord;
        this.canSaveOnUpdate = !options.parentRecord;
        this._virtualId = options.virtualId || false;
        this._isEvalContextReady = false;

        // Be careful that pending changes might not have been notified yet, so the "dirty" flag may
        // be false even though there are changes in a field. Consider calling "isDirty()" instead.
        this.dirty = false;
        this.selected = false;
        this.evalContext = {};
        this.evalContextWithVirtualIds = {};
        this._invalidFields = new Set();

        /** @type {Set<string>} */
        this._unsetRequiredFields = markRaw(new Set());
        this._closeInvalidFieldsNotification = () => {};

        const parentRecord = this._parentRecord;
        if (parentRecord) {
            this.evalContext = {
                get parent() {
                    return parentRecord.evalContext;
                },
            };
            this.evalContextWithVirtualIds = {
                get parent() {
                    return parentRecord.evalContextWithVirtualIds;
                },
            };
        }
        const missingFields = this.fieldNames.filter((fieldName) => !(fieldName in data));
        data = { ...this._getDefaultValues(missingFields), ...data };
        // In db, char, text and html fields can be not set (NULL) and set to the empty string. In
        // the UI, there's no difference, but in the eval context, it's not the same. The next
        // structure keeps track of the server values we received for those fields (which can thus
        // be false or a string). This allows us to properly build the eval context, and to always
        // expose string values (false fallbacks on the empty string) in this.data.
        this._textValues = markRaw({});
        this._setData(data);
    }

    /**
     * @param {RecordType<string, unknown>} data
     * @param {FieldSpecifications} [params]
     */
    _setData(data, { orderBys, keepChanges } = {}) {
        this._isEvalContextReady = false;
        if (this.resId) {
            this._values = this._parseServerValues(data, { orderBys });
            Object.assign(this._textValues, this._getTextValues(data));
        } else {
            const allVals = { ...this._getDefaultValues(), ...data };
            this._values = markRaw(this._parseServerValues(allVals, { orderBys }));
            Object.assign(this._textValues, this._getTextValues(allVals));
        }
        if (!keepChanges) {
            this._changes = markRaw({});
            this.dirty = false;
            this._savePoint = undefined;
            this._userChangedFields = markRaw(new Set());
            this._pendingOnchangeFields = markRaw(new Set());
        }
        this.data = { ...this._values, ...this._changes };
        this._setEvalContext();
        this._initialTextValues = { ...this._textValues };

        this._invalidFields.clear();
        if (!this.isNew && this.isInEdition && !this._parentRecord) {
            this._checkValidity();
        }
    }

    // -------------------------------------------------------------------------
    // Getter
    // -------------------------------------------------------------------------

    get canBeAbandoned() {
        return this.isNew && !this.dirty && this._manuallyAdded;
    }

    get hasData() {
        return true;
    }

    /** @type {boolean} */
    get isActive() {
        if ("active" in this.activeFields) {
            return this.data.active;
        } else if ("x_active" in this.activeFields) {
            return this.data.x_active;
        }
        return true;
    }

    get isInEdition() {
        if (this.config.mode === "readonly") {
            return false;
        } else {
            // FIXME: why the or ? if it's not in 'readonly' it's in 'edit', in which case the first is false ?
            return this.config.mode === "edit" || !this.resId;
        }
    }

    get isNew() {
        return !this.resId;
    }

    get isValid() {
        return !this._invalidFields.size;
    }

    get resId() {
        return this.config.resId;
    }

    get resIds() {
        return this.config.resIds;
    }

    get offlineId() {
        return this._offlineId;
    }

    /**
     * Whether the record has changes that could only be saved offline, i.e. that
     * aren't on the server yet.
     */
    get isSavedOffline() {
        return Boolean(this._scheduledChanges);
    }

    // -------------------------------------------------------------------------
    // Public
    // -------------------------------------------------------------------------

    archive() {
        return this.model.mutex.exec(() => this._toggleArchive(true));
    }

    async checkValidity({ displayNotification } = {}) {
        if (!this._urgentSave) {
            await this.model._askChanges();
        }
        return this._checkValidity({ displayNotification });
    }

    delete() {
        return this.model.mutex.exec(async () => {
            let unlinked = false;
            try {
                unlinked = await this.model.orm.webUnlink(this.resModel, [this.resId], {
                    context: this.context,
                });
            } catch (e) {
                if (e instanceof ConnectionLostError) {
                    return this.model.offlinePlugin.scheduleORM(
                        this.resModel,
                        "web_unlink",
                        [[this.resId]],
                        { context: this.context },
                        {
                            extras: getScheduleORMExtras(this.model, [this]),
                        }
                    );
                }
                throw e;
            }
            if (!unlinked) {
                return false;
            }
            const resIds = this.resIds.slice();
            const index = resIds.indexOf(this.resId);
            resIds.splice(index, 1);
            const resId = resIds[Math.min(index, resIds.length - 1)] || false;
            if (resId) {
                await this.model.load({ resId, resIds });
            } else {
                this.model._updateConfig(this.config, { resId: false }, { reload: false });
                this.dirty = false;
                this._changes = markRaw({});
                this._values = markRaw(this._parseServerValues(this._getDefaultValues()));
                this._textValues = markRaw({});
                this.data = { ...this._values };
                this._setEvalContext();
            }
        });
    }

    async discard() {
        if (this.model._closeUrgentSaveNotification) {
            this.model._closeUrgentSaveNotification();
        }
        await this.model._askChanges();
        return this.model.mutex.exec(() => this._discard());
    }

    duplicate() {
        return this.model.mutex.exec(async () => {
            const kwargs = { context: this.context };
            const index = this.resIds.indexOf(this.resId);
            const [resId] = await this.model.orm.call(
                this.resModel,
                "copy",
                [[this.resId]],
                kwargs
            );
            const resIds = this.resIds.slice();
            resIds.splice(index + 1, 0, resId);
            await this.model.load({ resId, resIds, mode: "edit" });
        });
    }

    /**
     * @param {FieldSpecifications} [params]
     */
    async getChanges({ withReadonly } = {}) {
        await this.model._askChanges();
        return this.model.mutex.exec(() => this._getChanges(this._changes, { withReadonly }));
    }

    async isDirty() {
        await this.model._askChanges();
        return this.dirty;
    }

    /**
     * @param {string} fieldName
     */
    isFieldInvalid(fieldName) {
        return this._invalidFields.has(fieldName);
    }

    /**
     * @param {string} fieldName
     */
    isFieldTranslatable(fieldName) {
        return this.model.allowTranslate && !!this.fields[fieldName].translate;
    }

    load() {
        if (arguments.length > 0) {
            throw new Error("Record.load() does not accept arguments");
        }
        return this.model.mutex.exec(() => this._load());
    }

    /**
     * Only reload if the record exists, and keep potential pending changes.
     *
     * @returns {Promise}
     */
    async safeLoad() {
        if (this.resId) {
            if (arguments.length > 0) {
                throw new Error("Record.safeLoad() does not accept arguments");
            }
            return this.model.mutex.exec(() => this._load({}, { keepChanges: true }));
        }
    }

    /**
     * Only save if the record is a main record, do not save if it is a one2many
     * record.
     *
     * @returns {Promise<boolean>}
     */
    async safeSave() {
        return !!this._parentRecord || (await this.save());
    }

    /**
     * @param {Parameters<Record["_save"]>[0]} options
     */
    async save(options) {
        await this.model._askChanges();
        return this.model.mutex.exec(() => this._save(options));
    }

    /**
     * @param {string} fieldName
     */
    async setInvalidField(fieldName) {
        this.dirty = true;
        return this._setInvalidField(fieldName);
    }

    /**
     * @param {string} fieldName
     */
    async resetFieldValidity(fieldName) {
        this.dirty = true;
        return this._resetFieldValidity(fieldName);
    }

    /**
     * @param {Mode} mode
     */
    switchMode(mode) {
        return this.model.mutex.exec(() => this._switchMode(mode));
    }

    toggleSelection(selected) {
        return this.model.mutex.exec(() => {
            this._toggleSelection(selected);
        });
    }

    unarchive() {
        return this.model.mutex.exec(() => this._toggleArchive(false));
    }

    update(changes) {
        if (this.model._urgentSave) {
            return this._update(changes);
        }
        return this.model.mutex.exec(async () => {
            const save = !this.isInEdition && this.canSaveOnUpdate;
            await this._update(changes, { withoutOnchange: save });
            if (save) {
                return this._save();
            }
        });
    }

    async urgentSave() {
        this.model._urgentSave = true;
        this.model.bus.trigger("WILL_SAVE_URGENTLY");
        if (!this.resId && !this.dirty) {
            return true;
        }
        const succeeded = await this._save({ reload: false });
        this.model._urgentSave = false;
        return succeeded;
    }

    saveToTranslate() {
        if (this._parentRecord && this.isNew) {
            // A new record in a relation is not translatable
            // We couldn't match the id from the server with "this"
            return false;
        }
        const root = this.model.root;
        let recordToSave;
        if (root instanceof Record && !this._noUpdateParent) {
            // Save the main Form view record if we are not an extended Record
            // => We are a record being edited in a x2m list
            //    OR the main record itself
            recordToSave = root;
        } else {
            // We are in editing a record in a main List view (root is not a Record)
            // OR a record in a X2M relation being edited in its Form view (this._noUpdateParent can be true)
            // We have an ID already, we just have to save the current changes
            // In order for the PY translations to update with any new value we have
            recordToSave = this;
        }
        return recordToSave.save();
    }

    setOfflineChanges(id) {
        let scheduledORM;
        if (id) {
            scheduledORM = this.model.offlinePlugin._ormToSync()[id];
        } else {
            scheduledORM = Object.values(this.model.offlinePlugin._ormToSync()).find(
                (s) =>
                    s.value.extras?.actionId === this.model.env.config.actionId &&
                    s.value.method === "web_save_offline" &&
                    s.value.extras.viewType === "form" && // Only changes made on a view form are applied
                    s.value.args[0]?.[0] === this.resId
            );
        }
        if (scheduledORM) {
            this._offlineId = scheduledORM.key;
            this._offlineChanges = markRaw(
                this._parseOfflineValues(scheduledORM.value.extras.changes)
            );
            this._offlineTimeStamp = scheduledORM.value.extras.timeStamp;
            // As when they are reopened online, the changes are left to the record when the
            // connection is back: it saves them, the scheduled call would do it a second time.
            this.model.offlinePlugin.setScheduledORMOwner(scheduledORM.key, async () => {
                if (!this.model.isAlive?.() || (this.config.isRoot && this.model.root !== this)) {
                    return false;
                }
                this._clearOfflineSave();
                return true;
            });
            const changedFields = scheduledORM.value.kwargs.changed_fields;
            return this.update(this._offlineChanges).then(() => {
                this._userChangedFields = markRaw(new Set(changedFields));
            });
        }
    }

    runPendingOnchanges() {
        return this.model.mutex.exec(() => this._runPendingOnchanges());
    }

    // -------------------------------------------------------------------------
    // Protected
    // -------------------------------------------------------------------------

    _addSavePoint() {
        this._savePoint = markRaw({
            dirty: this.dirty,
            textValues: { ...this._textValues },
            changes: { ...this._changes },
            userChanges: new Set(this._userChangedFields),
        });
        for (const fieldName in this._changes) {
            if (["one2many", "many2many"].includes(this.fields[fieldName].type)) {
                this._changes[fieldName]._addSavePoint();
            }
        }
    }

    _applyChanges(changes, serverChanges = {}) {
        // We need to generate the undo function before applying the changes
        const initialTextValues = { ...this._textValues };
        const initialChanges = { ...this._changes };
        const initialUserChanges = new Set(this._userChangedFields);
        const initialData = { ...toRaw(this.data) };
        const invalidFields = [...toRaw(this._invalidFields)];
        const undoChanges = () => {
            for (const fieldName of invalidFields) {
                this.setInvalidField(fieldName);
            }
            Object.assign(this.data, initialData);
            this._changes = markRaw(initialChanges);
            this._userChangedFields = markRaw(initialUserChanges);
            Object.assign(this._textValues, initialTextValues);
            this._setEvalContext();
        };

        // Apply changes
        for (const fieldName in changes) {
            let change = changes[fieldName];
            if (change instanceof Operation) {
                change = change.compute(this.data[fieldName]);
            }
            this._changes[fieldName] = change;
            this._userChangedFields.add(fieldName);
            this.data[fieldName] = change;
            if (this.fields[fieldName].type === "html") {
                this._textValues[fieldName] = change === false ? false : change.toString();
            } else if (["char", "text"].includes(this.fields[fieldName].type)) {
                this._textValues[fieldName] = change;
            }
        }

        // Apply server changes
        const parsedChanges = this._parseServerValues(serverChanges, { currentValues: this.data });
        for (const fieldName in parsedChanges) {
            this._changes[fieldName] = parsedChanges[fieldName];
            this._userChangedFields.delete(fieldName);
            this.data[fieldName] = parsedChanges[fieldName];
        }
        Object.assign(this._textValues, this._getTextValues(serverChanges));

        this._setEvalContext();

        // mark changed fields as valid if they were not, and re-evaluate required attributes
        // for all fields, as some of them might still be unset but become valid with those changes
        this._removeInvalidFields(...Object.keys(changes), ...Object.keys(serverChanges));
        this._checkValidity({ removeInvalidOnly: true });
        return undoChanges;
    }

    _applyDefaultValues() {
        const fieldNames = this.fieldNames.filter((fieldName) => !(fieldName in this.data));
        this._applyValues(this._getDefaultValues(fieldNames));
    }

    _applyValues(values) {
        const newValues = this._parseServerValues(values);
        Object.assign(this._values, newValues);
        for (const fieldName in newValues) {
            if (fieldName in this._changes) {
                if (["one2many", "many2many"].includes(this.fields[fieldName].type)) {
                    this._changes[fieldName] = newValues[fieldName];
                }
            }
        }
        Object.assign(this.data, this._values, this._changes);
        const textValues = this._getTextValues(values);
        Object.assign(this._initialTextValues, textValues);
        Object.assign(this._textValues, textValues, this._getTextValues(this._changes));
        this._setEvalContext();
    }

    _checkValidity({ silent, displayNotification, removeInvalidOnly } = {}) {
        const unsetRequiredFields = new Set();
        for (const fieldName in this.activeFields) {
            const fieldType = this.fields[fieldName].type;
            if (this._isInvisible(fieldName) || this.fields[fieldName].relatedPropertyField) {
                continue;
            }
            switch (fieldType) {
                case "boolean":
                case "float":
                case "integer":
                case "monetary":
                    continue;
                case "html":
                    if (this._isRequired(fieldName) && this.data[fieldName].length === 0) {
                        unsetRequiredFields.add(fieldName);
                    }
                    break;
                case "one2many":
                case "many2many": {
                    const list = this.data[fieldName];
                    if (
                        (this._isRequired(fieldName) && !list.count) ||
                        !list.records.every(
                            (r) => !r.dirty || r._checkValidity({ silent, removeInvalidOnly })
                        )
                    ) {
                        unsetRequiredFields.add(fieldName);
                    }
                    break;
                }
                case "properties": {
                    const value = this.data[fieldName];
                    if (value) {
                        const ok = value.every(
                            (propertyDefinition) =>
                                propertyDefinition.name &&
                                propertyDefinition.name.length &&
                                propertyDefinition.string &&
                                propertyDefinition.string.length
                        );
                        if (!ok) {
                            unsetRequiredFields.add(fieldName);
                        }
                    }
                    break;
                }
                case "json": {
                    if (
                        this._isRequired(fieldName) &&
                        (!this.data[fieldName] || !Object.keys(this.data[fieldName]).length)
                    ) {
                        unsetRequiredFields.add(fieldName);
                    }
                    break;
                }
                default:
                    if (!this.data[fieldName] && this._isRequired(fieldName)) {
                        unsetRequiredFields.add(fieldName);
                    }
            }
        }

        if (silent) {
            return !unsetRequiredFields.size;
        }

        if (removeInvalidOnly) {
            for (const fieldName of Array.from(this._unsetRequiredFields)) {
                if (!unsetRequiredFields.has(fieldName)) {
                    this._unsetRequiredFields.delete(fieldName);
                    this._invalidFields.delete(fieldName);
                }
            }
        } else {
            for (const fieldName of Array.from(this._unsetRequiredFields)) {
                this._invalidFields.delete(fieldName);
            }
            this._unsetRequiredFields.clear();
            for (const fieldName of unsetRequiredFields) {
                this._unsetRequiredFields.add(fieldName);
                this._invalidFields.add(fieldName);
            }
        }
        const isValid = !this._invalidFields.size;
        if (!isValid && displayNotification) {
            this._closeInvalidFieldsNotification = this._displayInvalidFieldNotification();
        }
        return isValid;
    }

    /**
     * Given a possibily incomplete value for a many2one field (i.e. a object { id, display_name } but
     * with id and/or display_name being undefined), return the complete value as follows:
     *  - if a display_name is given but no id, perform a name_create to get an id
     *  - if an id is given but display_name is undefined, call web_read to get the display_name
     *  - if both id and display_name are given, return the value as is
     *  - in any other cases, return false
     *
     * @param {{ id?: number; display_name?: string }} value
     * @param {string} fieldName
     * @param {string} resModel
     * @returns {Promise<false | { id: number; display_name: string; }>} the completed record { id, display_name } or false
     */
    async _completeMany2OneValue(value, fieldName, resModel) {
        const resId = value.id;
        const displayName = value.display_name;
        if (!resId && !displayName) {
            return false;
        }
        const context = getFieldContext(this, fieldName);
        if (!resId && displayName !== undefined) {
            const pair = await this.model.orm.call(resModel, "name_create", [displayName], {
                context,
            });
            return pair && { id: pair[0], display_name: pair[1] };
        }
        const activeField = this.activeFields[fieldName];
        const relatedFields = ["display_name"].concat(
            Object.keys(activeField.related?.activeFields || {})
        );
        if (resId && relatedFields.some((relatedField) => value[relatedField] === undefined)) {
            const fieldSpec = { display_name: {} };
            if (activeField.related) {
                Object.assign(
                    fieldSpec,
                    getFieldsSpec(
                        activeField.related.activeFields,
                        activeField.related.fields,
                        getBasicEvalContext(this.config)
                    )
                );
            }
            const kwargs = {
                context,
                specification: fieldSpec,
            };
            let records;
            try {
                records = await this.model.orm.webRead(resModel, [resId], kwargs);
            } catch (e) {
                if (e instanceof ConnectionLostError) {
                    // In the case of display_name is not in valie, `Unamed` will be shown, but it will work. (search create dialog case)
                    records = [value];
                } else {
                    throw e;
                }
            }
            for (const fieldName in records[0]) {
                const field = activeField.related?.fields[fieldName];
                if (field) {
                    records[0][fieldName] = parseServerValue(field, records[0][fieldName]);
                }
            }
            return records[0];
        }
        return value;
    }

    _computeDataContext() {
        const dataContext = {};
        const x2manyDataContext = {
            withVirtualIds: {},
            withoutVirtualIds: {},
        };
        const data = toRaw(this.data);
        for (const fieldName in data) {
            const value = data[fieldName];
            const field = this.fields[fieldName];
            if (field.relatedPropertyField) {
                continue;
            }
            if (["char", "text", "html"].includes(field.type)) {
                dataContext[fieldName] = this._textValues[fieldName];
            } else if (field.type === "one2many" || field.type === "many2many") {
                x2manyDataContext.withVirtualIds[fieldName] = value.currentIds;
                x2manyDataContext.withoutVirtualIds[fieldName] = value.currentIds.filter(
                    (id) => typeof id === "number"
                );
            } else if (value && field.type === "date") {
                dataContext[fieldName] = serializeDate(value);
            } else if (value && field.type === "datetime") {
                dataContext[fieldName] = serializeDateTime(value);
            } else if (value && field.type === "many2one") {
                dataContext[fieldName] = value.id;
            } else if (value && field.type === "reference") {
                dataContext[fieldName] = `${value.resModel},${value.resId}`;
            } else if (field.type === "properties") {
                dataContext[fieldName] = value.filter(
                    (property) => !property.definition_deleted !== false
                );
            } else {
                dataContext[fieldName] = value;
            }
        }
        dataContext.id = this.resId || false;
        return {
            withVirtualIds: { ...dataContext, ...x2manyDataContext.withVirtualIds },
            withoutVirtualIds: { ...dataContext, ...x2manyDataContext.withoutVirtualIds },
        };
    }

    /**
     * @param {RecordType<string, unknown>} data
     * @param {string} fieldName
     * @param {FieldSpecifications} [params]
     */
    _createStaticListDatapoint(data, fieldName, { orderBys } = {}) {
        const { related, limit, defaultOrderBy } = this.activeFields[fieldName];
        const relatedActiveFields = (related && related.activeFields) || {};
        const config = {
            resModel: this.fields[fieldName].relation,
            activeFields: relatedActiveFields,
            fields: (related && related.fields) || {},
            relationField: this.fields[fieldName].relation_field || false,
            offset: 0,
            resIds: data.map((r) => r.id),
            orderBy: orderBys?.[fieldName] || defaultOrderBy || [],
            limit: limit || (Object.keys(relatedActiveFields).length ? Number.MAX_SAFE_INTEGER : 1),
            context: {}, // will be set afterwards, see "_updateContext" in "_setEvalContext"
        };
        const options = {
            onUpdate: ({ withoutOnchange } = {}) =>
                this._update({ [fieldName]: [] }, { withoutOnchange }),
            parent: this,
        };
        return new this.model.constructor.StaticList(this.model, config, data, options);
    }

    _discard() {
        for (const fieldName in this._changes) {
            if (["one2many", "many2many"].includes(this.fields[fieldName].type)) {
                this._changes[fieldName]._discard();
            }
        }
        this._pendingOnchangeFields = markRaw(new Set());
        if (this._savePoint) {
            this.dirty = this._savePoint.dirty;
            this._changes = markRaw({ ...this._savePoint.changes });
            this._userChangedFields = markRaw(new Set(this._savePoint.userChanges));
            this._textValues = markRaw({ ...this._savePoint.textValues });
        } else {
            this.dirty = false;
            this._changes = markRaw({});
            this._userChangedFields = markRaw(new Set());
            this._textValues = markRaw({ ...this._initialTextValues });
        }
        this.data = { ...this._values, ...this._changes };
        this._savePoint = undefined;
        this._setEvalContext();
        this._invalidFields.clear();
        if (!this.isNew && this.isInEdition) {
            this._checkValidity();
        }
        this._closeInvalidFieldsNotification();
        this._closeInvalidFieldsNotification = () => {};
        this._restoreActiveFields();
        this.model.hooks.onRecordDiscarded(this);
    }

    _displayInvalidFieldNotification() {
        return this.model.notification.add(_t("Missing required fields"), { type: "danger" });
    }

    _formatServerValue(fieldType, value) {
        if (fieldType === "date") {
            return value ? serializeDate(value) : false;
        } else if (fieldType === "datetime") {
            return value ? serializeDateTime(value) : false;
        } else if (fieldType === "char" || fieldType === "text") {
            return value !== "" ? value : false;
        } else if (fieldType === "html") {
            return value && value.length ? value : false;
        } else if (fieldType === "many2one") {
            return value ? value.id : false;
        } else if (fieldType === "many2one_reference") {
            return value ? value.resId : 0;
        } else if (fieldType === "reference") {
            return value && value.resModel && value.resId
                ? `${value.resModel},${value.resId}`
                : false;
        } else if (fieldType === "properties") {
            return value.map((property) => {
                property = { ...property };
                for (const key of ["value", "default"]) {
                    let value;
                    if (property.type === "many2one") {
                        value = property[key] && [property[key].id, property[key].display_name];
                    } else if (
                        (property.type === "date" || property.type === "datetime") &&
                        typeof property[key] === "string"
                    ) {
                        // TO REMOVE: need refactoring PropertyField to use the same format as the server
                        value = property[key];
                    } else if (property[key] !== undefined) {
                        value = this._formatServerValue(property.type, property[key]);
                    }
                    property[key] = value;
                }
                return property;
            });
        }
        return value;
    }

    _formatOfflineValues(values, { changes } = { changes: true }) {
        const result = {};
        for (const [fieldName, value] of Object.entries(values)) {
            const field = this.fields[fieldName];
            switch (field.type) {
                case "one2many":
                case "many2many": {
                    if (value) {
                        result[fieldName] = {};
                        if (changes) {
                            result[fieldName].commands = value._getCommands();
                        }
                        result[fieldName].display_name = value._currentIds
                            .map((id) => value._cache[id])
                            .map((r) => getOfflineDisplayName(r))
                            .join(", ");
                    } else {
                        result[fieldName] = false;
                    }
                    break;
                }
                case "many2one": {
                    result[fieldName] = value;
                    break;
                }
                case "reference": {
                    result[fieldName] = value
                        ? {
                              id: { id: value.resId, model: value.resModel },
                              display_name: value.displayName,
                          }
                        : false;
                    break;
                }
                default:
                    result[fieldName] = this._formatServerValue(field.type, value);
            }
        }
        return result;
    }

    /**
     * @param {RecordType<string, unknown>} [changes]
     * @param {FieldSpecifications} [params]
     */
    _getChanges(changes = this._changes, { withReadonly } = {}) {
        if (!this.resId) {
            // Apply the initial changes when the record is new
            changes = { ...this._values, ...changes };
        }

        const result = {};
        for (const [fieldName, value] of Object.entries(changes)) {
            const field = this.fields[fieldName];
            if (fieldName === "id") {
                continue;
            }
            if (
                !withReadonly &&
                fieldName in this.activeFields &&
                this._isReadonly(fieldName) &&
                !this.activeFields[fieldName].forceSave
            ) {
                continue;
            }
            if (field.relatedPropertyField) {
                continue;
            }
            if (field.type === "one2many" || field.type === "many2many") {
                const commands = value._getCommands({ withReadonly });
                if (!this.isNew && !commands.length && !withReadonly) {
                    continue;
                }
                result[fieldName] = commands;
            } else {
                result[fieldName] = this._formatServerValue(field.type, value);
            }
        }
        return result;
    }

    _getDefaultValues(fieldNames = this.fieldNames) {
        const defaultValues = {};
        for (const fieldName of fieldNames) {
            switch (this.fields[fieldName].type) {
                case "integer":
                case "float":
                case "monetary":
                    defaultValues[fieldName] = fieldName === "id" ? false : 0;
                    break;
                case "one2many":
                case "many2many":
                    defaultValues[fieldName] = [];
                    break;
                default:
                    defaultValues[fieldName] = false;
            }
        }
        return defaultValues;
    }

    /**
     * @param {RecordType<string, unknown>} values
     */
    _getTextValues(values) {
        const textValues = {};
        for (const fieldName in values) {
            if (!this.activeFields[fieldName]) {
                continue;
            }
            if (["char", "text", "html"].includes(this.fields[fieldName].type)) {
                textValues[fieldName] = values[fieldName];
            }
        }
        return textValues;
    }

    /**
     * @param {string} fieldName
     */
    _isInvisible(fieldName) {
        const invisible = this.activeFields[fieldName].invisible;
        return invisible ? evaluateBooleanExpr(invisible, this.evalContextWithVirtualIds) : false;
    }

    /**
     * @param {string} fieldName
     */
    _isReadonly(fieldName) {
        const readonly = this.activeFields[fieldName].readonly;
        return readonly ? evaluateBooleanExpr(readonly, this.evalContextWithVirtualIds) : false;
    }

    /**
     * @param {string} fieldName
     */
    _isRequired(fieldName) {
        const required = this.activeFields[fieldName].required;
        return required ? evaluateBooleanExpr(required, this.evalContextWithVirtualIds) : false;
    }

    async _load(nextConfig = {}, options = {}) {
        if ("resId" in nextConfig && this.resId) {
            throw new Error("Cannot change resId of a record");
        }
        await this.model._updateConfig(this.config, nextConfig, {
            commit: (values) => {
                if (this.resId) {
                    this.model._updateSimilarRecords(this, values);
                }
                this._setData(values, { keepChanges: options.keepChanges });
            },
        });
    }

    /**
     * This function extracts all properties and adds them to fields and activeFields.
     *
     * @param {Object[]} properties the list of properties to be extracted
     * @param {string} fieldName name of the field containing the properties
     * @param {Array} parent Array with ['id, 'display_name'], representing the record to which the definition of properties is linked
     * @param {Object} currentValues current values of the record
     * @returns An object containing as key `${fieldName}.${property.name}` and as value the value of the property
     */
    _processProperties(properties, fieldName, parent, currentValues = {}) {
        const data = {};

        const hasCurrentValues = Object.keys(currentValues).length > 0;
        for (const property of properties) {
            const propertyFieldName = `${fieldName}.${property.name}`;

            // Add Unknown Property Field and ActiveField
            if (hasCurrentValues || !this.fields[propertyFieldName]) {
                this.fields[propertyFieldName] = {
                    ...property,
                    name: propertyFieldName,
                    relatedPropertyField: {
                        name: fieldName,
                    },
                    propertyName: property.name,
                    relation: property.comodel,
                    sortable: !["many2one", "many2many", "tags"].includes(property.type),
                };
            }
            if (hasCurrentValues || !this.activeFields[propertyFieldName]) {
                this.activeFields[propertyFieldName] = createPropertyActiveField(property);
            }

            if (!this.activeFields[propertyFieldName].relatedPropertyField) {
                this.activeFields[propertyFieldName].relatedPropertyField = {
                    name: fieldName,
                    id: parent?.id,
                    displayName: parent?.display_name,
                };
            }

            // Extract property data
            if (property.type === "many2many") {
                let staticList = currentValues[propertyFieldName];
                if (!staticList) {
                    staticList = this._createStaticListDatapoint(
                        (property.value || []).map((record) => ({
                            id: record[0],
                            display_name: record[1],
                        })),
                        propertyFieldName
                    );
                }
                data[propertyFieldName] = staticList;
            } else if (property.type === "many2one") {
                data[propertyFieldName] =
                    property.value && property.value.display_name === null
                        ? { id: property.value.id, display_name: _t("No Access") }
                        : property.value;
            } else {
                data[propertyFieldName] = property.value ?? false;
            }
        }

        return data;
    }

    /**
     * @param {RecordType<string, unknown>} serverValues
     * @param {FieldSpecifications} [params]
     */
    _parseServerValues(serverValues, { currentValues, orderBys } = {}) {
        const parsedValues = {};
        if (!serverValues) {
            return parsedValues;
        }
        for (const fieldName in serverValues) {
            const value = serverValues[fieldName];
            if (!this.activeFields[fieldName]) {
                continue;
            }
            const field = this.fields[fieldName];
            if (field.type === "one2many" || field.type === "many2many") {
                let staticList = currentValues?.[fieldName];
                let valueIsCommandList = true;
                // value can be a list of records or a list of commands (new record)
                valueIsCommandList = value.length > 0 && Array.isArray(value[0]);
                if (!staticList) {
                    let data = valueIsCommandList ? [] : value;
                    if (data.length > 0 && typeof data[0] === "number") {
                        data = data.map((resId) => ({ id: resId }));
                    }
                    staticList = this._createStaticListDatapoint(data, fieldName, { orderBys });
                    if (valueIsCommandList) {
                        staticList._applyInitialCommands(value);
                    }
                } else if (valueIsCommandList) {
                    staticList._applyCommands(value);
                }
                parsedValues[fieldName] = staticList;
            } else {
                parsedValues[fieldName] = parseServerValue(field, value);
                const parsedValue = parsedValues[fieldName];
                if (field.type === "many2one" && parsedValue) {
                    const relFields = this.activeFields[fieldName].related?.fields || {};
                    for (const relFieldName of Object.keys(parsedValues[fieldName])) {
                        const relField = relFields[relFieldName];
                        if (relField) {
                            const relValue = parsedValue[relFieldName];
                            parsedValue[relFieldName] = parseServerValue(relField, relValue);
                        }
                    }
                } else if (field.type === "properties") {
                    const parent = serverValues[field.definition_record];
                    Object.assign(
                        parsedValues,
                        this._processProperties(parsedValue, fieldName, parent, currentValues)
                    );
                }
            }
        }
        return parsedValues;
    }

    _parseOfflineValues(changes) {
        const result = {};
        for (const [fieldName, value] of Object.entries(changes)) {
            const field = this.fields[fieldName];
            switch (field.type) {
                case "one2many":
                case "many2many":
                    result[fieldName] = value ? value.commands : false;
                    break;
                default:
                    result[fieldName] = parseServerValue(field, value);
            }
        }
        return result;
    }

    async _preprocessMany2oneChanges(changes) {
        const proms = Object.entries(changes)
            .filter(([fieldName]) => this.fields[fieldName].type === "many2one")
            .map(async ([fieldName, value]) => {
                if (!value) {
                    changes[fieldName] = false;
                } else if (!this.activeFields[fieldName]) {
                    changes[fieldName] = value;
                } else {
                    const relation = this.fields[fieldName].relation;
                    return this._completeMany2OneValue(value, fieldName, relation).then((v) => {
                        changes[fieldName] = v;
                    });
                }
            });
        return Promise.all(proms);
    }

    async _preprocessMany2OneReferenceChanges(changes) {
        const proms = Object.entries(changes)
            .filter(([fieldName]) => this.fields[fieldName].type === "many2one_reference")
            .map(async ([fieldName, value]) => {
                if (!value) {
                    changes[fieldName] = false;
                } else if (typeof value === "number") {
                    // Many2OneReferenceInteger field only manipulates the id
                    changes[fieldName] = { resId: value };
                } else {
                    const relation = this.data[this.fields[fieldName].model_field];
                    return this._completeMany2OneValue(
                        { id: value.resId, display_name: value.displayName },
                        fieldName,
                        relation
                    ).then((v) => {
                        changes[fieldName] = { resId: v.id, displayName: v.display_name };
                    });
                }
            });
        return Promise.all(proms);
    }

    async _preprocessReferenceChanges(changes) {
        const proms = Object.entries(changes)
            .filter(([fieldName]) => this.fields[fieldName].type === "reference")
            .map(async ([fieldName, value]) => {
                if (!value) {
                    changes[fieldName] = false;
                } else {
                    return this._completeMany2OneValue(
                        { id: value.resId, display_name: value.displayName },
                        fieldName,
                        value.resModel
                    ).then((v) => {
                        changes[fieldName] = {
                            resId: v.id,
                            resModel: value.resModel,
                            displayName: v.display_name,
                        };
                    });
                }
            });
        return Promise.all(proms);
    }

    async _preprocessX2manyChanges(changes) {
        for (const [fieldName, commands] of Object.entries(changes)) {
            if (
                this.fields[fieldName].type !== "one2many" &&
                this.fields[fieldName].type !== "many2many"
            ) {
                continue;
            }
            await this.data[fieldName]._applyCommands(commands);
            changes[fieldName] = this.data[fieldName];
        }
    }

    _preprocessPropertiesChanges(changes) {
        for (const [fieldName, value] of Object.entries(changes)) {
            const field = this.fields[fieldName];
            if (field.type === "properties") {
                const parent =
                    changes[field.definition_record] || this.data[field.definition_record];
                Object.assign(
                    changes,
                    this._processProperties(value, fieldName, parent, this.data)
                );
            } else if (field && field.relatedPropertyField) {
                const [propertyFieldName, propertyName] = field.name.split(".");
                const propertiesData = this.data[propertyFieldName] || [];
                if (!propertiesData.find((property) => property.name === propertyName)) {
                    // try to change the value of a properties that has a different parent
                    this.model.notification.add(
                        _t(
                            "This record belongs to a different parent so you can not change this property."
                        ),
                        { type: "warning" }
                    );
                    return;
                }
                changes[propertyFieldName] = propertiesData.map((property) =>
                    property.name === propertyName ? { ...property, value } : property
                );
            }
        }
    }

    _preprocessHtmlChanges(changes) {
        for (const [fieldName, value] of Object.entries(changes)) {
            if (this.fields[fieldName].type === "html") {
                changes[fieldName] = value === false ? false : markup(value);
            }
        }
    }

    /**
     * @param {...string} fieldNames
     */
    _removeInvalidFields(...fieldNames) {
        for (const fieldName of fieldNames) {
            this._invalidFields.delete(fieldName);
        }
    }

    _restoreActiveFields() {
        if (!this._activeFieldsToRestore) {
            return;
        }
        this.model._updateConfig(
            this.config,
            {
                activeFields: { ...this._activeFieldsToRestore },
            },
            { reload: false }
        );
        this._activeFieldsToRestore = undefined;
    }

    async _save({ reload = true, onError, nextId } = {}) {
        if (this.model._closeUrgentSaveNotification) {
            this.model._closeUrgentSaveNotification();
        }
        const creation = !this.resId;
        if (nextId) {
            if (creation) {
                throw new Error("Cannot set nextId on a new record");
            }
            reload = true;
        }
        if (
            this._pendingOnchangeFields.size &&
            !this.model._urgentSave &&
            !this.model.offlinePlugin.isOffline()
        ) {
            await this._runPendingOnchanges();
        }
        // before saving, abandon new invalid, untouched records in x2manys
        for (const fieldName in this.activeFields) {
            const field = this.fields[fieldName];
            if (["one2many", "many2many"].includes(field.type) && !field.relatedPropertyField) {
                this.data[fieldName]._abandonRecords();
            }
        }
        if (!this._checkValidity({ displayNotification: true })) {
            return false;
        }
        // (not when the page is being closed: the urgent save must remain synchronous)
        if (
            this._scheduledChanges &&
            !this.model._urgentSave &&
            !(await this._isOfflineSaveScheduled())
        ) {
            // The changes saved offline have been synced by another tab, or discarded from
            // the offline systray. Saving them again would apply them twice or apply
            // discarded changes, and a new record would be created twice.
            if (creation) {
                this.model.notification.add(
                    _t(
                        "The changes saved offline for this record were already synchronized or discarded. Reload the page to continue."
                    ),
                    { type: "warning", sticky: true }
                );
                return false;
            }
            this._clearOfflineSave();
            await this._runPendingOnchanges();
        }
        const changes = this._getChanges();
        delete changes.id; // id never changes, and should not be written
        if (
            !creation &&
            !Object.keys(changes).length &&
            (!this._scheduledChanges || this.model._urgentSave)
        ) {
            if (nextId) {
                return this.model.load({ resId: nextId });
            }
            // toRaw to prevent effect
            this._changes = markRaw({});
            this.data = { ...this._values };
            this.dirty = false;
            return true;
        }
        if (
            this.model._urgentSave &&
            this.model.useSendBeaconToSaveUrgently &&
            !this.model.env.inDialog
        ) {
            // We are trying to sa ve urgently because the user is closing the page when offline.
            // Unfortunately, we can't save on IndexedDB before unload.
            if (this.model.offlinePlugin.isOffline()) {
                this.model._closeUrgentSaveNotification = this.model.notification.add(
                    _t(
                        `Heads up! Your recent changes cannot be saved automatically while you are offline. Please click the %(uploadIcon)s button now to ensure your work is saved before you exit this tab.`,
                        { uploadIcon: markup`<i class="oi oi-fw" data-icon="cloud_upload"></i>` }
                    ),
                    { sticky: true }
                );
                return false;
            }
            if (this._scheduledChanges) {
                // The changes saved offline aren't synchronized yet. A beacon can't remove
                // their scheduled call, which would then save them a second time (and
                // create a new record twice).
                this.model._closeUrgentSaveNotification = this.model.notification.add(
                    _t(
                        `Heads up! Your changes saved offline are not synchronized yet. Please click the %(uploadIcon)s button now to ensure your work is saved before you exit this tab.`,
                        { uploadIcon: markup`<i class="oi oi-fw" data-icon="cloud_upload"></i>` }
                    ),
                    { sticky: true }
                );
                return false;
            }
            // We are trying to save urgently because the user is closing the page. To
            // ensure that the save succeeds, we can't do a classic rpc, as these requests
            // can be cancelled (payload too heavy, network too slow, computer too fast...).
            // We instead use sendBeacon, which isn't cancellable. However, it has limited
            // payload (typically < 64k). So we try to save with sendBeacon, and if it
            // doesn't work, we will prevent the page from unloading.
            const route = `/web/dataset/call_kw/${this.resModel}/web_save`;
            const params = {
                model: this.resModel,
                method: "web_save",
                args: [this.resId ? [this.resId] : [], changes],
                kwargs: { context: this.context, specification: {} },
            };
            const data = { jsonrpc: "2.0", method: "call", params };
            const blob = new Blob([JSON.stringify(data)], { type: "application/json" });
            const succeeded = navigator.sendBeacon(route, blob);
            if (succeeded) {
                this._changes = markRaw({});
                this.dirty = false;
            } else {
                this.model._closeUrgentSaveNotification = this.model.notification.add(
                    _t(
                        `Heads up! Your recent changes are too large to save automatically. Please click the %(uploadIcon)s button now to ensure your work is saved before you exit this tab.`,
                        { uploadIcon: markup`<i class="oi oi-fw" data-icon="cloud_upload"></i>` }
                    ),
                    { sticky: true }
                );
            }
            return succeeded;
        }
        // changes saved offline are not on the server yet, they are saved with the new ones
        const allChanges = this._scheduledChanges
            ? composeChanges(this._scheduledChanges, changes, this.fields)
            : changes;
        const canProceed = await this.model.hooks.onWillSaveRecord(this, allChanges);
        if (canProceed === false) {
            return false;
        }
        // keep x2many orderBy if we stay on the same record
        const orderBys = {};
        if (!nextId) {
            for (const fieldName of this.fieldNames) {
                if (["one2many", "many2many"].includes(this.fields[fieldName].type)) {
                    orderBys[fieldName] = this.data[fieldName].orderBy;
                }
            }
        }
        let fieldSpec = {};
        if (reload) {
            fieldSpec = getFieldsSpec(
                this.activeFields,
                this.fields,
                getBasicEvalContext(this.config),
                { orderBys }
            );
        }
        const kwargs = {
            context: this.context,
            specification: fieldSpec,
            next_id: nextId,
        };
        let records = [];
        try {
            const ids = this.resId ? [this.resId] : [];
            if (this._scheduledChanges && this._pendingOnchangeFields.size) {
                records = await this.model.orm.call(
                    this.resModel,
                    "web_save_offline",
                    [ids, allChanges],
                    {
                        ...kwargs,
                        ...this._getOfflineOnchangeParams(this._getOfflineValsWithReadonly()),
                    }
                );
            } else {
                records = await this.model.orm.webSave(this.resModel, ids, allChanges, kwargs);
            }
        } catch (e) {
            if (e instanceof ConnectionLostError) {
                return this._offlineSave(allChanges);
            }
            if (onError && e instanceof RPCError) {
                return onError(e, {
                    discard: () => this._discard(),
                    retry: () => this._save(...arguments),
                });
            }
            if (!this.isInEdition) {
                await this._load({});
            }
            throw e;
        }
        if (reload && !records.length) {
            throw new FetchRecordError([nextId || this.resId]);
        }
        if (creation) {
            const resId = records[0].id;
            const resIds = this.resIds.concat([resId]);
            this.model._updateConfig(this.config, { resId, resIds }, { reload: false });
        }
        if (this._offlineId) {
            this._clearOfflineSave();
        }
        await this.model.hooks.onRecordSaved(this, allChanges);
        if (reload) {
            if (this.resId) {
                this.model._updateSimilarRecords(this, records[0]);
            }
            if (nextId) {
                this.model._updateConfig(this.config, { resId: nextId }, { reload: false });
            }
            if (this.config.isRoot) {
                this.model.hooks.onWillLoadRoot(this.config);
            }
            this._setData(records[0], { orderBys });
        } else {
            this._commitSave(records);
        }
        return true;
    }

    _commitSave(records) {
        this._values = markRaw({ ...this._values, ...this._changes });
        if ("id" in this.activeFields && records) {
            this._values.id = records[0].id;
        }
        for (const fieldName in this.activeFields) {
            const field = this.fields[fieldName];
            if (["one2many", "many2many"].includes(field.type) && !field.relatedPropertyField) {
                this._values[fieldName]?._clearCommands();
            }
        }
        this._changes = markRaw({});
        this._userChangedFields = markRaw(new Set());
        this._pendingOnchangeFields = markRaw(new Set());
        this.data = { ...this._values };
        this.dirty = false;
    }

    _clearOfflineSave() {
        this.model.offlinePlugin.removeScheduledORM(this._offlineId);
        this._offlineId = undefined;
        this._offlineChanges = undefined;
        this._offlineTimeStamp = undefined;
        this._scheduledChanges = undefined;
        this._scheduledValsWithReadonly = undefined;
        // only keep track of the changes that aren't saved yet
        const isUnsaved = (fieldName) => fieldName in this._changes;
        this._userChangedFields = markRaw(new Set([...this._userChangedFields].filter(isUnsaved)));
        this._pendingOnchangeFields = markRaw(
            new Set([...this._pendingOnchangeFields].filter(isUnsaved))
        );
    }

    /**
     * @returns {Promise<boolean>} whether the changes saved offline are still to be synced
     */
    async _isOfflineSaveScheduled() {
        const offlinePlugin = this.model.offlinePlugin;
        // another tab may have synced it: read the shared queue
        const keys = await offlinePlugin._idb.getAllKeys(OfflinePlugin.ORM_SYNC_TABLE_NAME);
        if (!keys) {
            return this._offlineId in offlinePlugin._ormToSync(); // IndexedDB unavailable
        }
        return keys.map(String).includes(String(this._offlineId));
    }

    /**
     * Saves the changes saved offline, when the connection is back and the record is
     * still displayed. Unlike the scheduled call, it gets the id of a new record and
     * the values of the server, such as the ids of the lines created offline. Changes
     * made since the offline save are kept, but not saved.
     */
    async _syncOfflineSave() {
        const scheduledORM = this.model.offlinePlugin._ormToSync()[this._offlineId];
        if (!scheduledORM) {
            return true; // saved by the user, or discarded from the offline systray meanwhile
        }
        if (!this.model.isAlive?.()) {
            return false; // closed meanwhile: the call is made as scheduled
        }
        const x2manyTypes = ["one2many", "many2many"];
        if (Object.keys(this._changes).some((f) => x2manyTypes.includes(this.fields[f].type))) {
            // Reading the record back would replace its lines, which have pending changes.
            // The next save of the record will save both, the call stays scheduled.
            return true;
        }
        const creation = !this.resId;
        const orderBys = {};
        for (const fieldName of this.fieldNames) {
            if (x2manyTypes.includes(this.fields[fieldName].type)) {
                orderBys[fieldName] = this.data[fieldName].orderBy;
            }
        }
        const specification = getFieldsSpec(
            this.activeFields,
            this.fields,
            getBasicEvalContext(this.config),
            { orderBys }
        );
        // unscoped: the call must complete, and the queue be cleaned, even if the view
        // is closed meanwhile (a scoped call would then never settle)
        const scheduledChanges = this._scheduledChanges;
        const { args, kwargs } = scheduledORM.value;
        const records = await this.model.orm.unscoped.call(
            this.resModel,
            "web_save_offline",
            args,
            { ...kwargs, specification }
        );
        this._clearOfflineSave();
        if (!this.model.isAlive?.()) {
            return true;
        }
        if (creation) {
            const resId = records[0].id;
            const resIds = this.resIds.concat([resId]);
            this.model._updateConfig(this.config, { resId, resIds }, { reload: false });
        }
        await this.model.hooks.onRecordSaved(this, scheduledChanges);
        if (!creation) {
            this.model._updateSimilarRecords(this, records[0]);
        }
        const hasChanges = Object.keys(this._changes).length > 0;
        this._setData(records[0], { orderBys, keepChanges: true });
        Object.assign(this._textValues, this._getTextValues(this._changes));
        this._setEvalContext();
        this.dirty = hasChanges;
        if (this.config.isRoot) {
            this.model.hooks.onRootUpdated(this);
        }
        // not awaited: the sync must not depend on the lifetime of the view
        this.runPendingOnchanges();
        return true;
    }

    /**
     * @returns {Object} values to make the pending onchanges with, including the ones
     *  already saved offline (whose x2many commands are cleared from the record)
     */
    _getOfflineValsWithReadonly() {
        const changes = this._getChanges(this._changes, { withReadonly: true });
        return markRaw(
            this._scheduledValsWithReadonly
                ? composeChanges(this._scheduledValsWithReadonly, changes, this.fields)
                : changes
        );
    }

    /**
     * @param {Object} valsWithReadonly see `_getOfflineValsWithReadonly`
     * @returns {Object} params of `web_save_offline`, for the onchanges that couldn't be made
     */
    _getOfflineOnchangeParams(valsWithReadonly) {
        const hasOnchanges = this._pendingOnchangeFields.size > 0;
        return {
            onchange_fields: [...this._pendingOnchangeFields],
            vals_w_readonly: hasOnchanges ? valsWithReadonly : {},
            onchange_spec: hasOnchanges
                ? getFieldsSpec(this.activeFields, this.fields, this.evalContext, {
                      withInvisible: true,
                  })
                : {},
            changed_fields: [...this._userChangedFields],
            fields_to_save: Object.keys(this.activeFields).filter(
                (fieldName) =>
                    !this._isReadonly(fieldName) || this.activeFields[fieldName].forceSave
            ),
        };
    }

    /**
     * @param {Object} [allChanges] changes to save, including the ones already saved offline
     */
    _offlineSave(allChanges) {
        // The changes are committed below, which clears the x2many commands, so they
        // can't be computed again from the record at the next offline save: the
        // changes of each offline save are composed with the ones already scheduled.
        if (!allChanges) {
            const changes = this._getChanges();
            delete changes.id; // id never changes, and should not be written
            allChanges = this._scheduledChanges
                ? composeChanges(this._scheduledChanges, changes, this.fields)
                : changes;
        }
        // the record is only changed once the call is scheduled, which can fail (e.g. in a
        // non-secure context), so that the save can be done again
        const scheduledChanges = markRaw({ ...allChanges });
        const valsWithReadonly = this._getOfflineValsWithReadonly();
        const userChangedFields = this._userChangedFields;
        const pendingOnchanges = this._pendingOnchangeFields;
        const offlineChanges = markRaw({ ...this._offlineChanges, ...this._changes });
        const formattedChanges = this._formatOfflineValues(offlineChanges);
        for (const fieldName in formattedChanges) {
            if (formattedChanges[fieldName]?.commands) {
                formattedChanges[fieldName].commands = scheduledChanges[fieldName] || [];
            }
        }

        const timeStamp = this._offlineTimeStamp || Date.now();
        this._offlineId = this.model.offlinePlugin.scheduleORM(
            this.resModel,
            "web_save_offline",
            [this.resId ? [this.resId] : [], scheduledChanges],
            { context: this.context, ...this._getOfflineOnchangeParams(valsWithReadonly) },
            {
                id: this._offlineId,
                // While the record is displayed, it syncs its offline save itself (see
                // `_syncOfflineSave`). Otherwise, the scheduled call is made as is.
                owner: async () => {
                    if (
                        !this.model.isAlive?.() ||
                        (this.config.isRoot && this.model.root !== this)
                    ) {
                        return false;
                    }
                    // If the view is closed while another operation holds the mutex, that
                    // operation never ends: stop waiting, unless the sync already started.
                    const closed = new Promise((resolve) =>
                        this.model.bus.addEventListener("WILL_DESTROY", resolve, { once: true })
                    );
                    let started = false;
                    const sync = (async () => {
                        await this.model._askChanges(); // changes not yet notified are kept too
                        return this.model.mutex.exec(() => {
                            started = true;
                            return this._syncOfflineSave();
                        });
                    })();
                    await Promise.race([sync, closed]);
                    return started ? sync : false;
                },
                extras: {
                    ...getScheduleORMExtras(this.model, [this]),
                    changes: formattedChanges,
                    originalValues: this._formatOfflineValues(
                        pick(this._values, ...Object.keys(offlineChanges)),
                        { changes: false }
                    ),
                    timeStamp,
                },
            }
        );
        this._scheduledChanges = scheduledChanges;
        this._scheduledValsWithReadonly = valsWithReadonly;
        this._offlineChanges = offlineChanges;
        this._offlineTimeStamp = timeStamp;

        this._commitSave();
        this._userChangedFields = userChangedFields;
        this._pendingOnchangeFields = pendingOnchanges;
        return true;
    }
    /**
     * For owl reactivity, it's better to only update the keys inside the evalContext
     * instead of replacing the evalContext itself, because a lot of components are
     * registered to the evalContext (but not necessarily keys inside it), and would
     * be uselessly re-rendered if we replace it by a brand new object.
     */
    _setEvalContext() {
        const evalContext = getBasicEvalContext(this.config);
        const dataContext = this._computeDataContext();
        Object.assign(this.evalContext, evalContext, dataContext.withoutVirtualIds);
        Object.assign(this.evalContextWithVirtualIds, evalContext, dataContext.withVirtualIds);
        this._isEvalContextReady = true;

        if (!this._parentRecord || this._parentRecord._isEvalContextReady) {
            for (const [fieldName, value] of Object.entries(toRaw(this.data))) {
                if (["one2many", "many2many"].includes(this.fields[fieldName].type)) {
                    value._updateContext(getFieldContext(this, fieldName));
                }
            }
        }
    }

    /**
     * @param {string} fieldName
     */
    async _setInvalidField(fieldName) {
        const canProceed = this.model.hooks.onWillSetInvalidField(this, fieldName);
        if (canProceed === false) {
            return;
        }
        if (toRaw(this._invalidFields).has(fieldName)) {
            return;
        }
        this._invalidFields.add(fieldName);
        if (this.selected && this.model.multiEdit && this.model.root._recordToDiscard !== this) {
            this._displayInvalidFieldNotification();
            await this.discard();
            this.switchMode("readonly");
        }
    }

    _resetFieldValidity(fieldName) {
        this._invalidFields.delete(fieldName);
    }

    /**
     * @param {Mode} mode
     */
    _switchMode(mode) {
        this.model._updateConfig(this.config, { mode }, { reload: false });
        if (mode === "readonly") {
            this._noUpdateParent = false;
            this._invalidFields.clear();
        }
    }

    /**
     * @param {boolean} state archive the records if true, otherwise unarchive them
     */
    async _toggleArchive(state) {
        const method = state ? "action_archive" : "action_unarchive";
        let action;
        try {
            action = await this.model.orm.call(this.resModel, method, [[this.resId]], {
                context: this.context,
            });
        } catch (e) {
            if (e instanceof ConnectionLostError) {
                return this.model.offlinePlugin.scheduleORM(
                    this.resModel,
                    method,
                    [[this.resId]],
                    { context: this.context },
                    {
                        extras: getScheduleORMExtras(this.model, [this]),
                    }
                );
            }
            throw e;
        }
        if (action && Object.keys(action).length) {
            this.model.action.doAction(action, { onClose: () => this._load() });
        } else {
            return this._load();
        }
    }

    _toggleSelection(selected) {
        if (typeof selected === "boolean") {
            this.selected = selected;
        } else {
            this.selected = !this.selected;
        }
        if (!this.selected && this.model.root.isDomainSelected) {
            this.model.root._selectDomain(false);
        }
    }

    async _runPendingOnchanges() {
        if (this._scheduledChanges) {
            // The server doesn't have the changes saved offline yet, and their x2many commands
            // are cleared from the record: the onchanges are made on the server with them, or
            // once they are synced.
            return;
        }
        const fieldNames = [...this._pendingOnchangeFields].filter(
            (fieldName) => fieldName in this._changes
        );
        if (!fieldNames.length) {
            return;
        }
        const values = await this._getOnchangeValues(pick(this._changes, ...fieldNames));
        if (values) {
            this._applyChanges({}, omit(values, ...this._userChangedFields));
            await this._onUpdate({});
            await this.model.hooks.onRecordChanged(this, this._getChanges());
        }
    }

    async _getOnchangeValues(changes) {
        for (const fieldName in changes) {
            if (changes[fieldName] instanceof Operation) {
                changes[fieldName] = changes[fieldName].compute(this.data[fieldName]);
            }
        }
        const onChangeFields = Object.keys(changes).filter(
            (fieldName) => this.activeFields[fieldName] && this.activeFields[fieldName].onChange
        );
        if (!onChangeFields.length) {
            return {};
        }

        const localChanges = this._getChanges(
            { ...this._changes, ...changes },
            { withReadonly: true }
        );
        if (this.config.relationField) {
            const parentRecord = this._parentRecord;
            localChanges[this.config.relationField] = parentRecord._getChanges(
                parentRecord._changes,
                { withReadonly: true }
            );
            if (!this._parentRecord.isNew) {
                localChanges[this.config.relationField].id = this._parentRecord.resId;
            }
        }
        onChangeFields.forEach((fieldName) => {
            this._pendingOnchangeFields.delete(fieldName);
        });
        return this.model._onchange(this.config, {
            changes: localChanges,
            fieldNames: onChangeFields,
            evalContext: toRaw(this.evalContext),
            onError: (e) => {
                if (e instanceof ConnectionLostError) {
                    onChangeFields.forEach((fieldName) =>
                        this._pendingOnchangeFields.add(fieldName)
                    );
                    return false;
                }
                // We apply changes and revert them after to force a render of the Field components
                const undoChanges = this._applyChanges(changes);
                undoChanges();
                throw e;
            },
        });
    }

    async _update(changes, { withoutOnchange, withoutParentUpdate } = {}) {
        this.dirty = true;
        const prom = Promise.all([
            this._preprocessMany2oneChanges(changes),
            this._preprocessMany2OneReferenceChanges(changes),
            this._preprocessReferenceChanges(changes),
            this._preprocessX2manyChanges(changes),
            this._preprocessPropertiesChanges(changes),
            this._preprocessHtmlChanges(changes),
        ]);
        if (!this.model._urgentSave) {
            await prom;
        }
        if (this.selected && this.model.multiEdit) {
            return this.model.root._multiSave(this, changes);
        }
        let onchangeServerValues = {};
        if (!this.model._urgentSave && !withoutOnchange) {
            onchangeServerValues = await this._getOnchangeValues(changes);
        }
        // changes inside the record set as value for a many2one field must trigger the onchange,
        // but can't be considered as changes on the parent record, so here we detect if many2one
        // fields really changed, and if not, we delete them from changes
        for (const fieldName in changes) {
            if (this.fields[fieldName].type === "many2one") {
                const curVal = toRaw(this.data[fieldName]);
                const nextVal = changes[fieldName];
                if (
                    curVal &&
                    nextVal &&
                    curVal.id === nextVal.id &&
                    curVal.display_name === nextVal.display_name
                ) {
                    delete changes[fieldName];
                }
            }
        }
        const undoChanges = this._applyChanges(changes, onchangeServerValues);
        if (Object.keys(changes).length > 0 || Object.keys(onchangeServerValues).length > 0) {
            try {
                await this._onUpdate({ withoutParentUpdate });
            } catch (e) {
                undoChanges();
                throw e;
            }
            await this.model.hooks.onRecordChanged(this, this._getChanges());
        }
    }
}
