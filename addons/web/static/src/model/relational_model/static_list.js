import { markRaw } from "@odoo/owl";
import { Domain } from "@web/core/domain";
import { x2ManyCommands } from "@web/core/orm_plugin";
import { intersection } from "@web/core/utils/arrays";
import { omit, pick } from "@web/core/utils/objects";
import { completeActiveFields, getFieldsSpec } from "@web/model/relational_model/utils";
import { DataPoint } from "./datapoint";
import { fromUnityToServerValues, getBasicEvalContext, getId, patchActiveFields } from "./utils";
import { ConnectionLostError } from "@web/core/network/rpc";

/**
 * @typedef {import("./record").Record} RelationalRecord
 */

function compareFieldValues(v1, v2, fieldType) {
    if (fieldType === "many2one") {
        v1 = v1 ? v1.display_name : "";
        v2 = v2 ? v2.display_name : "";
    }
    return v1 < v2;
}

function compareRecords(r1, r2, orderBy, fields) {
    const { name, asc } = orderBy[0];
    function getValue(record, fieldName) {
        return fieldName === "id" ? record.resId : record.data[fieldName];
    }
    const v1 = asc ? getValue(r1, name) : getValue(r2, name);
    const v2 = asc ? getValue(r2, name) : getValue(r1, name);
    if (compareFieldValues(v1, v2, fields[name].type)) {
        return -1;
    }
    if (compareFieldValues(v2, v1, fields[name].type)) {
        return 1;
    }
    if (orderBy.length > 1) {
        return compareRecords(r1, r2, orderBy.slice(1), fields);
    }
    return 0;
}

function copyRecordData(record, copyFields = []) {
    const data = {};
    for (const [name, value] of Object.entries(record.data)) {
        if (
            ![...copyFields, "display_name"].includes(name) &&
            (record._isReadonly(name) || record._isInvisible(name)) &&
            !record._isRequired(name)
        ) {
            continue;
        }
        switch (record.fields[name].type) {
            case "many2many": {
                const list = record.data[name];
                data[name] = list.currentIds.map((id) => {
                    let data;
                    if (list._cache[id]) {
                        data = copyRecordData(list._cache[id]);
                    }
                    return [x2ManyCommands.LINK, id, data];
                });
                break;
            }
            case "one2many":
                // Not supported => that field is left empty
                break;
            default:
                // record.data is in client side format, it must be serialized for the server
                data[name] = record._formatServerValue(record.fields[name].type, value);
        }
    }
    return data;
}

export class StaticList extends DataPoint {
    static type = "StaticList";

    /**
     * @type {typeof DataPoint.prototype.setup<{
     *  onUpdate?: () => unknown;
     *  parent?: RelationalRecord;
     * }>}
     */
    setup(_config, data, options = {}) {
        this._parent = options.parent;
        this._onUpdate = options.onUpdate;
        this._cache = markRaw({});
        this._commands = [];
        this._initialCommands = [];
        this._savePoint = undefined;
        this._unknownRecordCommands = {}; // tracks update commands on records we haven't fetched yet
        this._currentIds = [...this.resIds];
        this._initialCurrentIds = [...this.currentIds];
        this._needsReordering = false;
        this._tmpIncreaseLimit = 0;
        this._search = null; // { query, hiddenIds } while a search is active (see @search)
        // In kanban and non editable list views, x2many records can be opened in a form view in
        // dialog, which may contain other fields than the kanban or list view. The next map keeps
        // tracks of records we already opened in dialog and thus for which we already modified the
        // config to add the form view's fields in activeFields. It also stores the optional
        // position at which each new record must be added to the list.
        this._extendedRecords = new Map();

        this.count = this.resIds.length;
        this.handleField = Object.keys(this.activeFields).find(
            (fieldName) => this.activeFields[fieldName].isHandle
        );

        /** @type {RelationalRecord[]} */
        this.records = data
            .slice(this.offset, this.limit)
            .map((r) => this._createRecordDatapoint(r));
    }

    // -------------------------------------------------------------------------
    // Getters
    // -------------------------------------------------------------------------

    get currentIds() {
        return this._currentIds;
    }

    get editedRecord() {
        return this.records.find((record) => record.isInEdition);
    }

    get evalContext() {
        const evalContext = getBasicEvalContext(this.config);
        evalContext.parent = this._parent.evalContext;
        return evalContext;
    }

    get limit() {
        return this.config.limit;
    }

    get offset() {
        return this.config.offset;
    }

    get orderBy() {
        return this.config.orderBy;
    }

    get resIds() {
        return this.config.resIds;
    }

    get searchQuery() {
        return this._search?.query || "";
    }

    get selection() {
        return [];
    }

    /**
     * Number of records matching the active search, i.e. the number of records
     * to paginate over (equals the count when there is no search).
     */
    get visibleCount() {
        return this._search ? this._getVisibleIds().length : this.count;
    }

    // -------------------------------------------------------------------------
    // Public
    // -------------------------------------------------------------------------

    /**
     * Adds a new record to an x2many relation. If params.record is given, adds
     * given record (use case: after saving the form dialog in a, e.g., non
     * editable x2many list). Otherwise, do an onchange to get the initial
     * values and create a new Record (e.g. after clicking on Add a line in an
     * editable x2many list).
     *
     * @param {Object} params
     * @param {"top"|"bottom"} [params.position]
     * @param {Object} [params.activeFields=this.activeFields]
     * @param {boolean} [params.withoutParent=false]
     */
    addNewRecord(params) {
        return this.model.mutex.exec(async () => {
            const { activeFields, context, mode, position, withoutParent } = params;
            const record = await this._createNewRecordDatapoint({
                activeFields,
                context,
                position,
                withoutParent,
                manuallyAdded: true,
                mode,
            });
            await this._addRecord(record, { position });
            await this._onUpdate({ withoutOnchange: !record._checkValidity({ silent: true }) });
            return record;
        });
    }

    /**
     * @param {number} index
     * @param {Object} [options]
     * @param {Object} [options.context]
     * @param {"edit" | "readonly"} [options.mode]
     */
    addNewRecordAtIndex(index, options = {}) {
        return this.model.mutex.exec(async () => {
            const newRecord = await this._addNewRecordAtIndex(index, options);
            await this._onUpdate();
            return newRecord;
        });
    }

    /**
     * @param {[number, any, any][]} commands
     * @param {Object} [options]
     * @param {boolean} [options.canAddOverLimit]
     * @param {boolean} [options.sort]
     * @returns {Promise<void>}
     */
    applyCommands(commands, options = {}) {
        return this.model.mutex.exec(async () => {
            await this._applyCommands(commands, omit(options, "sort"));
            if (options.sort) {
                await this._sort();
            }
            await this._onUpdate();
        });
    }

    canResequence() {
        return this.handleField && this.orderBy.length && this.orderBy[0].name === this.handleField;
    }

    clear() {
        return this.model.mutex.exec(async () => {
            await this._applyCommands([[x2ManyCommands.CLEAR]]);
            await this._onUpdate();
        });
    }

    delete(record) {
        return this.model.mutex.exec(async () => {
            const recordId = record.resId || record._virtualId;
            if (!this._currentIds.includes(recordId)) {
                return;
            }
            await this._applyCommands([[x2ManyCommands.DELETE, recordId]]);
            // All records of last page are deleted => reload the new last page
            if (this.visibleCount === this.offset && this.offset > 0) {
                await this._load({ offset: Math.max(this.offset - this.limit, 0) });
            }
            await this._onUpdate();
        });
    }

    /**
     * @param {RelationalRecord[]} records
     * @param {Object} [options={}]
     * @param {number} [options.targetIndex]
     * @returns {Promise<void>}
     */
    duplicateRecords(records = [], options = {}) {
        return this.model.mutex.exec(async () => {
            await this._duplicateRecords(records, options);
            await this._onUpdate();
        });
    }

    async enterEditMode(record) {
        const canProceed = await this.leaveEditMode();
        if (canProceed) {
            await record.switchMode("edit");
        }
        return canProceed;
    }

    /**
     * This method is meant to be used in a very specific usecase: when an x2many record is viewed
     * or edited through a form view dialog (e.g. x2many kanban or non editable list). In this case,
     * the form typically contains different fields than the kanban or list, so we need to "extend"
     * the fields and activeFields. If the record opened in a form view dialog already exists, we
     * modify it's config to add the new fields. If it is a new record, we create it with the
     * extended config.
     *
     * @param {Object} params
     * @param {Object} params.activeFields
     * @param {Object} params.fields
     * @param {Object} [params.context]
     * @param {boolean} [params.withoutParent]
     * @param {string} [params.mode]
     * @param {"top"|"bottom"} [params.position]
     * @param {RelationalRecord} [record]
     * @returns {RelationalRecord}
     */
    extendRecord(params, record) {
        return this.model.mutex.exec(async () => {
            // extend fields and activeFields of the list with those given in params
            completeActiveFields(this.config.activeFields, params.activeFields);
            Object.assign(this.fields, params.fields);
            const activeFields = { ...params.activeFields };
            for (const fieldName in this.activeFields) {
                if (fieldName in activeFields) {
                    patchActiveFields(activeFields[fieldName], this.activeFields[fieldName]);
                } else {
                    activeFields[fieldName] = this.activeFields[fieldName];
                }
            }

            if (record) {
                record._noUpdateParent = true;
                record._activeFieldsToRestore = { ...this.config.activeFields };
                const config = {
                    ...record.config,
                    ...params,
                    activeFields,
                    fields: this.fields,
                };

                // case 1: the record already exists
                if (this._extendedRecords.has(record.id)) {
                    // case 1.1: the record has already been extended
                    // -> simply store a savepoint
                    this.model._updateConfig(record.config, config, { reload: false });
                    record._addSavePoint();
                    return record;
                }
                // case 1.2: the record is extended for the first time, and it now potentially has
                // more fields than before (or x2many fields displayed differently)
                // -> if it isn't a new record, load it to retrieve the values of new fields
                // -> generate default values for new fields
                // -> recursively update the config of the record and it's sub datapoints
                // -> apply the loaded values in the case of a not new record
                // -> store a savepoint
                // These operations must be done in that specific order to ensure that the model is
                // mutated only once (in a tick), and that datapoints have the correct config to
                // handle field values they receive.
                let data = {};
                if (!record.isNew) {
                    const evalContext = Object.assign({}, record.evalContext, config.context);
                    const resIds = [record.resId];
                    [data] = await this.model._loadRecords({ ...config, resIds }, evalContext);
                }
                this.model._updateConfig(record.config, config, { reload: false });
                record._applyDefaultValues();
                for (const fieldName in record.activeFields) {
                    if (["one2many", "many2many"].includes(record.fields[fieldName].type)) {
                        const list = record.data[fieldName];
                        const patch = {
                            activeFields: activeFields[fieldName].related.activeFields,
                            fields: activeFields[fieldName].related.fields,
                        };
                        for (const subRecord of Object.values(list._cache)) {
                            this.model._updateConfig(subRecord.config, patch, {
                                reload: false,
                            });
                        }
                        this.model._updateConfig(list.config, patch, { reload: false });
                    }
                }
                record._applyValues(data);
                const commands = this._unknownRecordCommands[record.resId];
                delete this._unknownRecordCommands[record.resId];
                if (commands) {
                    this._applyCommands(commands);
                }
                record._addSavePoint();
            } else {
                // case 2: the record is a new record
                // -> simply create one with the extended config
                record = await this._createNewRecordDatapoint({
                    activeFields,
                    context: params.context,
                    withoutParent: params.withoutParent,
                    position: params.position,
                    manuallyAdded: true,
                });
                record._activeFieldsToRestore = { ...this.config.activeFields };
                record._noUpdateParent = true;
            }
            // mark the record as being extended, to go through case 1.1 next time
            this._extendedRecords.set(record.id, params.position);

            return record;
        });
    }

    forget(record) {
        return this.model.mutex.exec(async () => {
            await this._applyCommands([[x2ManyCommands.UNLINK, record.resId]]);
            await this._onUpdate();
        });
    }

    async leaveEditMode({ discard, canAbandon, validate } = {}) {
        if (this.editedRecord) {
            await this.model._askChanges(false);
        }
        return this.model.mutex.exec(async () => {
            let editedRecord = this.editedRecord;
            if (editedRecord) {
                const isValid = editedRecord._checkValidity();
                if (!isValid && validate) {
                    return false;
                }
                if (canAbandon !== false && !validate) {
                    this._abandonRecords([editedRecord], { force: true });
                    if (!this.editedRecord) {
                        // the row was abandoned: the parent may still hold values from the
                        // onchange done when it was added
                        await this._onUpdate({ withoutOnchange: !isValid });
                    }
                }
                // if we still have an editedRecord, it means it hasn't been abandonned
                editedRecord = this.editedRecord;
                if (editedRecord) {
                    if (isValid && !editedRecord.dirty && discard) {
                        return false;
                    }
                    if (isValid || (!editedRecord.dirty && !editedRecord._manuallyAdded)) {
                        editedRecord._switchMode("readonly");
                    }
                }
            }
            return !this.editedRecord;
        });
    }

    linkTo(resId, serverData) {
        return this.model.mutex.exec(async () => {
            await this._applyCommands([[x2ManyCommands.LINK, resId, serverData]]);
            await this._onUpdate();
        });
    }

    unlinkFrom(resId) {
        return this.model.mutex.exec(async () => {
            await this._applyCommands([[x2ManyCommands.UNLINK, resId]]);
            await this._onUpdate();
        });
    }

    load({ limit, offset, orderBy } = {}) {
        return this.model.mutex.exec(async () => {
            const editedRecord = this.editedRecord;
            if (editedRecord && !(await editedRecord.checkValidity())) {
                return;
            }
            limit = limit !== undefined ? limit : this.limit;
            offset = offset !== undefined ? offset : this.offset;
            orderBy = orderBy !== undefined ? orderBy : this.orderBy;
            return this._load({ limit, offset, orderBy });
        });
    }

    moveRecords(recordIds, refId, _targetGroupId) {
        return this.resequence(recordIds, refId);
    }

    sortBy(fieldName) {
        return this.model.mutex.exec(() => this._sortBy(fieldName));
    }

    async addAndRemove({ add, remove } = {}) {
        return this.model.mutex.exec(async () => {
            const commands = [
                ...(add || []).map((id) => [x2ManyCommands.LINK, id]),
                ...(remove || []).map((id) => [x2ManyCommands.UNLINK, id]),
            ];
            await this._applyCommands(commands, { canAddOverLimit: true });
            await this._onUpdate();
        });
    }

    /**
     * @param {string[]} movedIds x2many lists have no selection, so records are always
     *  moved one at a time
     */
    async resequence([movedId], targetId) {
        return this.model.mutex.exec(() => this._resequence(movedId, targetId));
    }

    /**
     * Restricts the displayed records to the ones for which at least one of the
     * given fields matches the query, with the semantic of the "ilike" operator.
     *
     * This only affects the display: the content of the relation and its pending
     * commands are left untouched, and records added while the search is active
     * are displayed. Records with unsaved changes are evaluated locally, the
     * other ones are evaluated by the server, so that they don't need to be
     * loaded.
     *
     * @param {string} query the query to search, an empty query clears the search
     * @param {string[]} fieldNames names of char, text or many2one fields
     * @returns {Promise<void>}
     */
    search(query, fieldNames) {
        return this.model.mutex.exec(async () => {
            if (query === this.searchQuery) {
                return;
            }
            if (query) {
                const matchingIds = await this._getMatchingIds(query, fieldNames);
                const hiddenIds = new Set(this._currentIds.filter((id) => !matchingIds.has(id)));
                this._search = markRaw({ query, hiddenIds });
                await this._load({ offset: 0 });
            } else {
                const limit = this.limit - this._tmpIncreaseLimit;
                this._search = null;
                this._tmpIncreaseLimit = 0;
                await this._load({ offset: 0, limit });
            }
        });
    }

    set(resIds) {
        return this.model.mutex.exec(async () => {
            await this._applyCommands([[x2ManyCommands.SET, false, resIds]]);
            await this._onUpdate();
        });
    }

    /**
     * This method is meant to be called when a record, which has previously been extended to be
     * displayed in a form view dialog (see @extendRecord) is saved. In this case, we may need to
     * add this record to the list (if it is a new one), and to notify the parent record of the
     * update. We may also want to sort the list.
     *
     * @param {RelationalRecord} record
     */
    validateExtendedRecord(record) {
        return this.model.mutex.exec(async () => {
            if (!this._currentIds.includes(record.isNew ? record._virtualId : record.resId)) {
                // new record created, not yet in the list
                const position = this._extendedRecords.get(record.id);
                await this._addRecord(record, { position });
            } else if (!record.dirty) {
                return;
            }
            await this._onUpdate();
            record._restoreActiveFields();
            record._savePoint = undefined;
        });
    }

    // -------------------------------------------------------------------------
    // Protected
    // -------------------------------------------------------------------------

    _abandonRecords(records = this.records, { force } = {}) {
        for (const record of records) {
            if (record.canBeAbandoned && (force || !record._checkValidity())) {
                const virtualId = record._virtualId;
                const index = this._currentIds.findIndex((id) => id === virtualId);
                this._currentIds.splice(index, 1);
                this.records.splice(
                    this.records.findIndex((r) => r === record),
                    1
                );
                this._commands = this._commands.filter((c) => c[1] !== virtualId);
                this.count--;
                if (this._tmpIncreaseLimit > 0) {
                    this.model._updateConfig(
                        this.config,
                        { limit: this.limit - 1 },
                        { reload: false }
                    );
                    this._tmpIncreaseLimit--;
                }
            }
        }
    }

    async _addRecord(record, { position, sort = true } = {}) {
        const command = [x2ManyCommands.CREATE, record._virtualId];
        if (position === "top") {
            this.records.unshift(record);
            if (this.records.length > this.limit) {
                this.records.pop();
            }
            this._currentIds.splice(this._toCurrentIdsIndex(this.offset), 0, record._virtualId);
            this._commands.unshift(command);
        } else if (position === "bottom") {
            this.records.push(record);
            const index = this._toCurrentIdsIndex(this.offset + this.limit);
            this._currentIds.splice(index, 0, record._virtualId);
            if (this.records.length > this.limit) {
                this._tmpIncreaseLimit++;
                const nextLimit = this.limit + 1;
                this.model._updateConfig(this.config, { limit: nextLimit }, { reload: false });
            }
            this._commands.push(command);
        } else {
            const currentIds = [...this._currentIds, record._virtualId];
            if (this.orderBy.length && sort) {
                await this._sort(currentIds);
            } else {
                if (this.records.length < this.limit) {
                    this.records.push(record);
                }
            }
            this._currentIds = currentIds;
            this._commands.push(command);
        }
        this.count++;
        this._needsReordering = true;
    }

    async _addNewRecordAtIndex(index, options = {}) {
        const newRecord = await this._createNewRecordDatapoint({
            context: options.context,
            manuallyAdded: true,
            mode: options.mode || "edit",
        });
        if (this.records.length === this.limit) {
            this._tmpIncreaseLimit++;
            const nextLimit = this.limit + 1;
            this.model._updateConfig(this.config, { limit: nextLimit }, { reload: false });
        }
        const targetId = this.records[index]?.id ?? null;
        await this._addRecord(newRecord);
        await this._resequence(newRecord.id, targetId);
        newRecord.dirty = false;
        return newRecord;
    }

    _addSavePoint() {
        for (const id in this._cache) {
            this._cache[id]._addSavePoint();
        }
        this._savePoint = markRaw({
            _commands: [...this._commands],
            _currentIds: [...this._currentIds],
            count: this.count,
        });
    }

    async _applyCommands(commands, { canAddOverLimit } = {}) {
        const { CLEAR, CREATE, UPDATE, DELETE, UNLINK, LINK, SET } = x2ManyCommands;

        // For performance reasons, we split commands by record ids, such that we have quick access
        // to all commands concerning a given record. At the end, we re-build the list of commands
        // from this structure.
        let lastCommandIndex = -1;
        let commandsByIds = {};
        function addOwnCommand(command) {
            let id = command[1];
            if (!id) {
                id = "global"; // global commands: CLEAR and SET
                commandsByIds[id] = []; // only the last CLEAR or SET command is relevant
            } else {
                commandsByIds[id] = commandsByIds[id] || [];
            }
            commandsByIds[id].push({ command, index: ++lastCommandIndex });
        }
        function getOwnCommands(id = "global") {
            commandsByIds[id] = commandsByIds[id] || [];
            return commandsByIds[id];
        }
        for (const command of this._commands) {
            addOwnCommand(command);
        }

        // For performance reasons, we accumulate removed ids (commands DELETE and UNLINK), and at
        // the end, we filter once this.records and this._currentIds to remove them.
        let removedIds = {};
        let recordsToLoad = [];
        const currentIdsSet = new Set(this._currentIds);
        let nextRecords = [...this.records];
        let nextCurrentIds = [...this.currentIds];
        const initialTmpIncreaseLimit = this._tmpIncreaseLimit;
        let nextTmpIncreaseLimit = initialTmpIncreaseLimit;
        let resetOffset = false;
        for (const command of commands) {
            switch (command[0]) {
                case CREATE: {
                    const virtualId = getId("virtual");
                    const record = this._createRecordDatapoint(command[2], { virtualId });
                    nextRecords.push(record);
                    addOwnCommand([CREATE, virtualId]);
                    const index = this._toCurrentIdsIndex(
                        this.offset + this.limit + nextTmpIncreaseLimit,
                        nextCurrentIds
                    );
                    nextCurrentIds.splice(index, 0, virtualId);
                    nextTmpIncreaseLimit = Math.max(nextRecords.length - this.limit, 0);
                    break;
                }
                case UPDATE: {
                    const existingCommand = getOwnCommands(command[1]).some(
                        (x) => x.command[0] === CREATE || x.command[0] === UPDATE
                    );
                    if (!existingCommand) {
                        addOwnCommand([UPDATE, command[1]]);
                    }
                    const record = this._cache[command[1]];
                    if (!record) {
                        // the record isn't in the cache, it means it is on a page we haven't loaded
                        // so we say the record is "unknown", and store all update commands we
                        // receive about it in a separated structure, s.t. we can easily apply them
                        // later on after loading the record, if we ever load it.
                        if (!(command[1] in this._unknownRecordCommands)) {
                            this._unknownRecordCommands[command[1]] = [];
                        }
                        this._unknownRecordCommands[command[1]].push(command);
                    } else if (command[1] in this._unknownRecordCommands) {
                        // this case is more tricky: the record is in the cache, but it isn't loaded
                        // yet, as we are currently loading it (see below, where we load missing
                        // records for the current page)
                        this._unknownRecordCommands[command[1]].push(command);
                    } else {
                        const changes = {};
                        for (const fieldName in command[2]) {
                            if (["one2many", "many2many"].includes(this.fields[fieldName].type)) {
                                const invisible = record.activeFields[fieldName]?.invisible;
                                if (
                                    invisible === "True" ||
                                    invisible === "1" ||
                                    !(fieldName in record.activeFields) // this record hasn't been extended
                                ) {
                                    if (!(command[1] in this._unknownRecordCommands)) {
                                        this._unknownRecordCommands[command[1]] = [];
                                    }
                                    this._unknownRecordCommands[command[1]].push(command);
                                    continue;
                                }
                            }
                            changes[fieldName] = command[2][fieldName];
                        }
                        record._applyChanges(
                            record._parseServerValues(changes, { currentValues: record.data })
                        );
                    }
                    break;
                }
                case DELETE:
                case UNLINK: {
                    // If we receive an UNLINK command and we already have a SET command
                    // containing the record to unlink, we just remove it from the SET command.
                    if (command[0] === UNLINK) {
                        const globalCommand = getOwnCommands();
                        if (globalCommand && globalCommand[0] === SET) {
                            const ids = globalCommand[2].filter((id) => id !== command[1]);
                            globalCommand[2] = [SET, false, ids];
                            break;
                        }
                    }
                    const ownCommands = getOwnCommands(command[1]);
                    if (command[0] === DELETE) {
                        const hasCreateCommand = ownCommands.some((x) => x.command[0] === CREATE);
                        ownCommands.splice(0); // reset to the empty list
                        if (!hasCreateCommand) {
                            addOwnCommand([DELETE, command[1]]);
                        }
                    } else {
                        const linkToIndex = ownCommands.findIndex((x) => x.command[0] === LINK);
                        if (linkToIndex >= 0) {
                            ownCommands.splice(linkToIndex, 1);
                        } else {
                            const hasCreateCommand = ownCommands.some(
                                (x) => x.command[0] === CREATE
                            );
                            ownCommands.splice(0); // reset to the empty list
                            if (!hasCreateCommand) {
                                addOwnCommand([UNLINK, command[1]]);
                            }
                        }
                    }
                    removedIds[command[1]] = true;
                    break;
                }
                case LINK: {
                    let record;
                    if (command[1] in this._cache) {
                        record = this._cache[command[1]];
                    } else {
                        record = this._createRecordDatapoint({ ...command[2], id: command[1] });
                    }
                    if (currentIdsSet.has(record.resId) && !removedIds[record.resId]) {
                        break;
                    }
                    if (!this.limit || nextRecords.length < this.limit || canAddOverLimit) {
                        if (!command[2]) {
                            recordsToLoad.push(record);
                        }
                        nextRecords.push(record);
                        if (nextRecords.length > this.limit) {
                            nextTmpIncreaseLimit = nextRecords.length - this.limit;
                        }
                    }
                    nextCurrentIds.push(record.resId);
                    currentIdsSet.add(record.resId);
                    addOwnCommand([command[0], command[1]]);
                    break;
                }
                case CLEAR: {
                    commandsByIds = {};
                    nextRecords = [];
                    nextCurrentIds = [];
                    recordsToLoad = [];
                    removedIds = {};
                    resetOffset = Boolean(this._search);
                    this._search = null;
                    nextTmpIncreaseLimit = this._tmpIncreaseLimit;
                    addOwnCommand([CLEAR]);
                    break;
                }
                case SET: {
                    // Keep UPDATE commands for records that remain in the relation.
                    const nextCommandsByIds = {};
                    for (const id of command[2]) {
                        if (!commandsByIds[id]) {
                            continue;
                        }
                        nextCommandsByIds[id] = commandsByIds[id].filter((c) => c[0] === UPDATE);
                    }
                    commandsByIds = nextCommandsByIds;
                    nextCurrentIds = [...command[2]];
                    nextRecords = nextCurrentIds.map(
                        (id) => this._cache[id] || this._createRecordDatapoint({ id })
                    );
                    recordsToLoad = [...nextRecords];
                    resetOffset = Boolean(this._search);
                    this._search = null;
                    nextTmpIncreaseLimit = Math.max(nextCurrentIds.length - this.limit, 0);
                    removedIds = {};
                    addOwnCommand([SET, false, [...nextCurrentIds]]);
                }
            }
        }

        // Filter out removed records and ids
        if (Object.keys(removedIds).length) {
            let removeCommandsByIdsCopy = Object.assign({}, removedIds);
            nextRecords = nextRecords.filter((r) => {
                const id = r.resId || r._virtualId;
                if (removeCommandsByIdsCopy[id]) {
                    delete removeCommandsByIdsCopy[id];
                    return false;
                }
                return true;
            });
            removeCommandsByIdsCopy = Object.assign({}, removedIds);
            nextCurrentIds = nextCurrentIds.filter((id) => {
                if (removeCommandsByIdsCopy[id]) {
                    delete removeCommandsByIdsCopy[id];
                    return false;
                }
                return true;
            });
        }

        // Fill the page if it isn't full w.r.t. the limit. This may happen if we aren't on the last
        // page and records of the current have been removed, or if we applied commands to remove
        // some records and to add others, but we were on the limit.
        const nbMissingRecords = this.limit - nextRecords.length;
        if (nbMissingRecords > 0) {
            const lastRecordIndex = this.limit + this.offset;
            const firstRecordIndex = lastRecordIndex - nbMissingRecords;
            const nextRecordIds = this._getVisibleIds(nextCurrentIds).slice(
                firstRecordIndex,
                lastRecordIndex
            );
            for (const id of this._getResIdsToLoad(nextRecordIds)) {
                const record = this._createRecordDatapoint({ id }, { dontApplyCommands: true });
                recordsToLoad.push(record);
            }
            for (const id of nextRecordIds) {
                nextRecords.push(this._cache[id]);
            }
        }

        // Load records and apply changes on the loaded records
        const resIds = recordsToLoad.map((r) => r.resId);
        if (resIds.length) {
            let recordValues;
            try {
                recordValues = await this.model._loadRecords({ ...this.config, resIds });
            } catch (e) {
                if (e instanceof ConnectionLostError) {
                    recordValues = await this.model.offlinePlugin.readMany2XRecords(
                        this.resModel,
                        resIds
                    );
                } else {
                    throw e;
                }
            }
            const proms = [];
            for (let i = 0; i < recordsToLoad.length; i++) {
                const record = recordsToLoad[i];
                record._applyValues(recordValues[i]);
                const commands = this._unknownRecordCommands[record.resId];
                if (commands) {
                    delete this._unknownRecordCommands[record.resId];
                    proms.push(this._applyCommands(commands));
                }
            }
            await Promise.all(proms);
        }

        // Re-generate the new list of commands
        this._commands = Object.values(commandsByIds)
            .flat()
            .sort((x, y) => x.index - y.index)
            .map((x) => x.command);

        // Apply new list of records, ids, count and limit
        this.records = nextRecords;
        this._currentIds = nextCurrentIds;
        this.count = this._currentIds.length;
        this._tmpIncreaseLimit = nextTmpIncreaseLimit;
        this.model._updateConfig(
            this.config,
            {
                limit: this.limit + this._tmpIncreaseLimit - initialTmpIncreaseLimit,
                ...(resetOffset ? { offset: 0 } : {}),
            },
            { reload: false }
        );
    }

    _applyInitialCommands(commands) {
        this._applyCommands(commands);
        this._initialCommands = [...commands];
        this._initialCurrentIds = [...this._currentIds];
    }

    async _createNewRecordDatapoint(params = {}) {
        const changes = {};
        if (!params.withoutParent && this.config.relationField) {
            changes[this.config.relationField] = this._parent._getChanges();
            if (!this._parent.isNew) {
                changes[this.config.relationField].id = this._parent.resId;
            }
        }
        const values = await this.model._loadNewRecord(
            {
                resModel: this.resModel,
                activeFields: params.activeFields || this.activeFields,
                fields: this.fields,
                context: Object.assign({}, this.context, params.context),
            },
            { changes, evalContext: this.evalContext }
        );

        if (this.canResequence() && this.records.length) {
            const position = params.position || "bottom";
            const order = this.orderBy[0];
            const asc = !order || order.asc;
            let value;
            if (position === "top") {
                const isOnFirstPage = this.offset === 0;
                value = this.records[0].data[this.handleField];
                if (isOnFirstPage) {
                    if (asc) {
                        value = value > 0 ? value - 1 : 0;
                    } else {
                        value = value + 1;
                    }
                }
            } else if (position === "bottom") {
                value = this.records[this.records.length - 1].data[this.handleField];
                const isOnLastPage = this.limit + this.offset >= this.visibleCount;
                if (isOnLastPage) {
                    if (asc) {
                        value = value + 1;
                    } else {
                        value = value > 0 ? value - 1 : 0;
                    }
                }
            }
            values[this.handleField] = value;
        }
        return this._createRecordDatapoint(values, {
            mode: params.mode || "edit",
            virtualId: getId("virtual"),
            activeFields: params.activeFields,
            manuallyAdded: params.manuallyAdded,
        });
    }

    _createRecordDatapoint(data, params = {}) {
        const resId = data.id || false;
        if (!resId && !params.virtualId) {
            throw new Error("You must provide a virtualId if the record has no id");
        }
        const id = resId || params.virtualId;
        const config = {
            context: this.context,
            activeFields: Object.assign({}, params.activeFields || this.activeFields),
            resModel: this.resModel,
            fields: params.fields || this.fields,
            relationField: this.config.relationField,
            resId,
            resIds: resId ? [resId] : [],
            mode: params.mode || "readonly",
            isMonoRecord: true,
        };
        const { CREATE, UPDATE } = x2ManyCommands;
        const options = {
            parentRecord: this._parent,
            onUpdate: async ({ withoutParentUpdate }) => {
                const id = record.isNew ? record._virtualId : record.resId;
                if (!this.currentIds.includes(id)) {
                    // the record hasn't been added to the list yet (we're currently creating it
                    // from a dialog)
                    return;
                }
                const hasCommand = this._commands.some(
                    (c) => (c[0] === CREATE || c[0] === UPDATE) && c[1] === id
                );
                if (!hasCommand) {
                    this._commands.push([UPDATE, id]);
                }
                if (record._noUpdateParent) {
                    // the record is edited from a dialog, so we don't want to notify the parent
                    // record to be notified at each change inside the dialog (it will be notified
                    // at the end when the dialog is saved)
                    return;
                }
                if (!withoutParentUpdate) {
                    await this._onUpdate({
                        withoutOnchange: !record._checkValidity({ silent: true }),
                    });
                }
            },
            virtualId: params.virtualId,
            manuallyAdded: params.manuallyAdded,
        };
        const record = this._buildRecord(config, data, options);
        this._cache[id] = record;
        if (!params.dontApplyCommands) {
            const commands = this._unknownRecordCommands[id];
            if (commands) {
                delete this._unknownRecordCommands[id];
                this._applyCommands(commands);
            }
        }
        return record;
    }

    _buildRecord(config, data, options) {
        return new this.model.constructor.Record(this.model, config, data, options);
    }

    _clearCommands() {
        this._commands = [];
        this._unknownRecordCommands = {};
    }

    _discard() {
        for (const id in this._cache) {
            this._cache[id]._discard();
        }
        if (this._savePoint) {
            this._commands = this._savePoint._commands;
            this._currentIds = this._savePoint._currentIds;
            this.count = this._savePoint.count;
        } else {
            this._commands = [];
            this._currentIds = [...this.resIds];
            this.count = this.resIds.length;
        }
        this._unknownRecordCommands = {};
        const wasSearched = Boolean(this._search);
        this._search = null;
        const limit = this.limit - this._tmpIncreaseLimit;
        const offset = wasSearched ? 0 : this.offset;
        this._tmpIncreaseLimit = 0;
        this.model._updateConfig(this.config, { limit, offset }, { reload: false });
        this.records = this._currentIds
            .slice(offset, offset + limit)
            .map((resId) => this._cache[resId]);
        if (!this._savePoint) {
            this._applyCommands(this._initialCommands);
        }
        this._savePoint = undefined;
    }

    async _duplicateRecords(records, options) {
        const targetIndex = options.targetIndex ?? this.records.indexOf(records.at(-1)) + 1;
        const copyFields = options.copyFields || [];
        let sequence;
        if (this.handleField) {
            sequence = this.records[targetIndex - 1].data[this.handleField] + 1;
        }

        let parentChanges;
        if (this.config.relationField) {
            parentChanges = this._parent._getChanges();
            if (!this._parent.isNew) {
                parentChanges.id = this._parent.resId;
            }
        }

        const recordsList = records.map((record) => {
            const changes = { ...copyRecordData(record, copyFields) };
            if (this.handleField) {
                changes[this.handleField] = sequence++;
            }
            if (parentChanges) {
                changes[this.config.relationField] = { ...parentChanges };
            }

            // keep ids false since we're creating new records
            return {
                id: false,
                virtual_id: false,
                values: changes,
                field_names: [],
            };
        });

        const fieldsSpec = getFieldsSpec(this.activeFields, this.fields, this.evalContext, {
            withInvisible: true,
        });

        const responses = await this.model.orm.call(
            this.resModel,
            "onchange_batch",
            [recordsList, fieldsSpec],
            {
                context: { ...this.context, ...options.context },
            }
        );

        const valuesList = responses.map(({ result: { value, warning } }) => {
            if (warning) {
                this.model._displayOnchangeWarning(warning);
            }
            return value;
        });

        const newRecords = valuesList.map((values) =>
            this._createRecordDatapoint(values, {
                mode: "readonly",
                virtualId: getId("virtual"),
            })
        );

        const localIncreaseLimit = this.records.length + records.length - this.limit;
        if (localIncreaseLimit > 0) {
            this._tmpIncreaseLimit += localIncreaseLimit;
            const nextLimit = this.limit + localIncreaseLimit;
            this.model._updateConfig(this.config, { limit: nextLimit }, { reload: false });
        }

        const commands = [];
        if (this.handleField) {
            // `this.records.slice(targetIndex)` is wrong
            // we need to iterate on ALL the next records even the ones on the next pages..
            for (const record of this.records.slice(targetIndex)) {
                commands.push(
                    x2ManyCommands.update(record.resId || record._virtualId, {
                        [this.handleField]: sequence++,
                    })
                );
            }
            await this._applyCommands(commands);
        }

        await Promise.all(newRecords.map((record) => this._addRecord(record, { sort: false })));

        if (this.orderBy.length) {
            await this._sort();
        }
    }

    _getCommands({ withReadonly } = {}) {
        const { CREATE, UPDATE, LINK } = x2ManyCommands;
        const commands = [];
        for (const command of this._commands) {
            if (command[0] === UPDATE && command[1] in this._unknownRecordCommands) {
                // the record has never been loaded, but we received update commands from the
                // server for it, so we need to sanitize them (as they contained unity values)
                const uCommands = this._unknownRecordCommands[command[1]];
                for (const uCommand of uCommands) {
                    const values = fromUnityToServerValues(
                        uCommand[2],
                        this.fields,
                        this.activeFields,
                        { withReadonly, context: this.context }
                    );
                    commands.push([uCommand[0], uCommand[1], values]);
                }
            } else if (command[0] === CREATE || command[0] === UPDATE) {
                const record = this._cache[command[1]];
                if (command[0] === CREATE && record.resId) {
                    // we created a new record, but it has already been saved (e.g. because we clicked
                    // on a view button in the x2many dialog), so replace the CREATE command by a
                    // LINK
                    commands.push([LINK, record.resId]);
                } else {
                    const values = record._getChanges(record._changes, { withReadonly });
                    if (command[0] === CREATE || Object.keys(values).length) {
                        commands.push([command[0], command[1], values]);
                    }
                }
            } else {
                commands.push(command);
            }
        }
        return commands;
    }

    /**
     * @param {string} query
     * @param {string[]} fieldNames
     * @returns {Promise<Set<number|string>>} ids of the records matching the query
     */
    async _getMatchingIds(query, fieldNames) {
        if (!fieldNames.length) {
            return new Set();
        }
        const domain = Domain.or(fieldNames.map((fieldName) => [[fieldName, "ilike", query]]));
        const updatedIds = new Set(
            this._commands.filter((c) => c[0] === x2ManyCommands.UPDATE).map((c) => c[1])
        );
        const localIds = [];
        const serverIds = [];
        for (const id of this._currentIds) {
            if (typeof id === "string" || updatedIds.has(id)) {
                localIds.push(id);
            } else {
                serverIds.push(id);
            }
        }

        const matchingIds = new Set();
        if (serverIds.length) {
            const ids = await this.model.orm.search(
                this.resModel,
                Domain.and([[["id", "in", serverIds]], domain]).toList(),
                { context: { ...this.context, active_test: false } }
            );
            for (const id of ids) {
                matchingIds.add(id);
            }
        }
        await this._loadMissingRecords(localIds);
        for (const id of localIds) {
            const record = this._cache[id];
            const values = {};
            for (const fieldName of fieldNames) {
                const value = record.data[fieldName];
                values[fieldName] =
                    (this.fields[fieldName].type === "many2one" ? value?.display_name : value) ||
                    false;
            }
            if (domain.contains(values)) {
                matchingIds.add(id);
            }
        }
        return matchingIds;
    }

    _getResIdsToLoad(resIds, fieldNames = this.fieldNames) {
        return resIds.filter((resId) => {
            if (typeof resId === "string") {
                // this is a virtual id, we don't want to read it
                return false;
            }
            const record = this._cache[resId];
            if (!record) {
                // record hasn't been loaded yet
                return true;
            }
            // record has already been loaded -> check if we already read all orderBy fields
            fieldNames = fieldNames.filter((fieldName) => fieldName !== "id");
            return intersection(fieldNames, record.fieldNames).length !== fieldNames.length;
        });
    }

    /**
     * @param {(number|string)[]} [ids=this._currentIds]
     * @returns {(number|string)[]} the given ids, without those hidden by the search
     */
    _getVisibleIds(ids = this._currentIds) {
        if (!this._search) {
            return ids;
        }
        const { hiddenIds } = this._search;
        return ids.filter((id) => !hiddenIds.has(id));
    }

    async _load({
        limit = this.limit,
        offset = this.offset,
        orderBy = this.orderBy,
        nextCurrentIds = this._currentIds,
    } = {}) {
        const currentIds = this._getVisibleIds(nextCurrentIds).slice(offset, offset + limit);
        await this._loadMissingRecords(currentIds);
        this.records = currentIds.map((id) => this._cache[id]);
        this._currentIds = nextCurrentIds;
        await this.model._updateConfig(this.config, { limit, offset, orderBy }, { reload: false });
    }

    async _loadFieldValues(resIds, fieldNames) {
        const idsToLoad = this._getResIdsToLoad(resIds, fieldNames);
        if (idsToLoad.length) {
            const activeFields = pick(this.activeFields, ...fieldNames);
            const config = { ...this.config, resIds: idsToLoad, activeFields };
            const records = await this.model._loadRecords(config);
            for (const record of records) {
                this._createRecordDatapoint(record, { activeFields });
            }
        }
    }

    /**
     * @param {(number|string)[]} ids
     */
    async _loadMissingRecords(ids) {
        const resIds = this._getResIdsToLoad(ids);
        if (resIds.length) {
            const records = await this.model._loadRecords(
                { ...this.config, resIds },
                this.evalContext
            );
            for (const record of records) {
                this._createRecordDatapoint(record);
            }
        }
    }

    async _resequence(movedId, targetId) {
        let records;
        if (this._search) {
            await this._loadFieldValues(this._currentIds, [this.handleField]);
            records = this._currentIds.map((id) => this._cache[id]);
        } else {
            records = [...this.records];
        }
        const order = this.orderBy.find((o) => o.name === this.handleField);
        const asc = !order || order.asc;

        // Find indices
        const fromIndex = records.findIndex((r) => r.id === movedId);
        let toIndex = 0;
        if (targetId !== null) {
            const targetIndex = records.findIndex((r) => r.id === targetId);
            toIndex = fromIndex > targetIndex ? targetIndex + 1 : targetIndex;
        }

        const getSequence = (rec) => rec && rec.data[this.handleField];

        // Determine what records need to be modified
        const firstIndex = Math.min(fromIndex, toIndex);
        const lastIndex = Math.max(fromIndex, toIndex) + 1;
        let reorderAll = false;
        let lastSequence = (asc ? -1 : 1) * Infinity;
        for (let index = 0; index < records.length; index++) {
            const sequence = getSequence(records[index]);
            if ((asc && lastSequence >= sequence) || (!asc && lastSequence <= sequence)) {
                reorderAll = true;
                break;
            }
            lastSequence = sequence;
        }

        // Perform the resequence in the list of records
        const [record] = records.splice(fromIndex, 1);
        records.splice(toIndex, 0, record);

        // Creates the list of to modify
        let toReorder = records;
        if (!reorderAll) {
            toReorder = toReorder.slice(firstIndex, lastIndex).filter((r) => r.id !== movedId);
            if (fromIndex < toIndex) {
                toReorder.push(record);
            } else {
                toReorder.unshift(record);
            }
        }
        if (!asc) {
            toReorder.reverse();
        }

        const sequences = toReorder.map(getSequence);
        const offset = sequences.length && Math.min(...sequences);

        const proms = [];
        for (const [i, record] of Object.entries(toReorder)) {
            proms.push(
                record._update(
                    { [this.handleField]: offset + Number(i) },
                    { withoutParentUpdate: true }
                )
            );
        }
        await Promise.all(proms);

        await this._sort();
        await this._onUpdate();
    }

    async _sort(currentIds = this.currentIds, orderBy = this.orderBy) {
        const fieldNames = orderBy.map((o) => o.name);
        await this._loadFieldValues(currentIds, fieldNames);
        const allRecords = currentIds.map((id) => this._cache[id]);
        const sortedRecords = allRecords.sort((r1, r2) =>
            compareRecords(r1, r2, orderBy, this.fields)
        );
        await this._load({
            orderBy,
            nextCurrentIds: sortedRecords.map((r) => r.resId || r._virtualId),
        });
        this._needsReordering = false;
    }

    async _sortBy(fieldName) {
        let orderBy = [...this.orderBy];
        if (fieldName) {
            if (orderBy.length && orderBy[0].name === fieldName) {
                if (!this._needsReordering) {
                    if (orderBy[0].asc) {
                        orderBy[0] = { name: orderBy[0].name, asc: false };
                    } else {
                        orderBy = [{ name: "id", asc: true }];
                    }
                }
            } else {
                orderBy = orderBy.filter((o) => o.name !== fieldName);
                orderBy.unshift({
                    name: fieldName,
                    asc: true,
                });
            }
        }
        return this._sort(this._currentIds, orderBy);
    }

    /**
     * Converts an index among the visible ids (see @_getVisibleIds) into the
     * index of the same position in the given ids, such that records can be
     * inserted at a given position of the displayed list while a search is
     * active. An index past the visible ids is converted into the index just
     * after the last visible id.
     *
     * @param {number} index
     * @param {(number|string)[]} [ids=this._currentIds]
     * @returns {number}
     */
    _toCurrentIdsIndex(index, ids = this._currentIds) {
        if (!this._search) {
            return index;
        }
        const visibleIds = this._getVisibleIds(ids);
        if (index < visibleIds.length) {
            return ids.indexOf(visibleIds[index]);
        }
        return visibleIds.length ? ids.indexOf(visibleIds.at(-1)) + 1 : ids.length;
    }

    _updateContext(context) {
        Object.assign(this.context, context);
        for (const record of Object.values(this._cache)) {
            record._setEvalContext();
        }
    }
}
