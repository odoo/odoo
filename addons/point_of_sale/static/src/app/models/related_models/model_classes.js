import {
    RELATION_TYPES,
    DATE_TIME_TYPE,
    X2MANY_TYPES,
    RAW_SYMBOL,
    convertRawToDateTime,
    convertRawToDate,
    STORE_SYMBOL,
} from "./utils";
import { Base } from "./base";

// It allows us to track which fields have been dynamically added to the model.
// This is usefull to avoid conflicts during Hoot tests, where the model class prototype
// is shared across multiple tests, and we want to ensure that dynamic fields are not
// redefined or conflict with existing properties.
const INITIALIZED_CLASSES = new Set();

/** @type {?(record: Base, field: string, relation: string, id: number|string) => void} */
let missingRecordListener = null;

/**
 * Follows the links to records that are not in memory, e.g. to help the developers. Such a link
 * gives nothing, without any error.
 *
 * @param {?(record: Base, field: string, relation: string, id: number|string) => void} listener
 *     called each time such a link is read, with the record, its field, and the model and id of
 *     the missing record; null: none any more
 */
export function setMissingRecordListener(listener) {
    missingRecordListener = listener;
}

/**
 * Processes model definitions to dynamically define getter and setter properties
 * on model fields, providing controlled access to the raw data.
 */
export function processModelClasses(modelDefs, modelClasses = {}) {
    const modelNames = new Set(Object.keys(modelDefs));
    const modelClassSetupFns = [];
    for (const modelName of modelNames) {
        if (INITIALIZED_CLASSES.has(modelName)) {
            continue; // Skip already initialized classes in the registry
        }

        const fields = modelDefs[modelName];
        let ModelRecordClass = modelClasses[modelName];

        if (!ModelRecordClass) {
            ModelRecordClass = class ModelRecord extends Base {};
            ModelRecordClass.enableLazyGetters = false;
        } else {
            if (ModelRecordClass.setupFn) {
                modelClassSetupFns.push(ModelRecordClass.setupFn.bind(ModelRecordClass));
            }
        }

        const excludedLazyGetters = [];
        if (modelClasses[modelName]) {
            INITIALIZED_CLASSES.add(modelName);
        }

        modelClasses[modelName] = ModelRecordClass;

        for (const fieldName in fields) {
            const field = fields[fieldName];
            if (field.dummy || fieldName === "id") {
                continue;
            }
            if (fieldName in ModelRecordClass.prototype) {
                throw new Error(
                    `The property "${fieldName}" defined in the class "${ModelRecordClass.name}" matches an existing model "${modelName}" property. Please use a different property name.`
                );
            }
            const isRelationNotInModelDef = field.relation && !modelNames.has(field.relation);
            if (!RELATION_TYPES.has(field.type) || isRelationNotInModelDef) {
                if (!DATE_TIME_TYPE.has(field.type)) {
                    excludedLazyGetters.push(fieldName);
                }
                Object.defineProperty(ModelRecordClass.prototype, fieldName, {
                    get: function () {
                        const value = this[RAW_SYMBOL][fieldName];
                        if (DATE_TIME_TYPE.has(field.type)) {
                            return field.type === "datetime"
                                ? convertRawToDateTime(this, value, field)
                                : convertRawToDate(this, value, field);
                        } else if (isRelationNotInModelDef && value instanceof Set) {
                            return immutableArray(
                                [...value],
                                `The '${fieldName}' array cannot be modified.`
                            );
                        }
                        return value;
                    },
                    set: function (newValue) {
                        this.update({ [fieldName]: newValue });
                    },
                    enumerable: true,
                });
            } else {
                const relationModel = field.relation;
                const updateErrorMessage = `The '${fieldName}' array cannot be modified. Use the update method instead.`;
                if (X2MANY_TYPES.has(field.type)) {
                    Object.defineProperty(ModelRecordClass.prototype, fieldName, {
                        get: function () {
                            const rawValue = this[RAW_SYMBOL][fieldName];
                            const result = [];
                            if (rawValue?.size) {
                                for (const recordID of rawValue) {
                                    const record = this[STORE_SYMBOL].getById(
                                        relationModel,
                                        recordID
                                    );
                                    if (record) {
                                        //avoid empty records,
                                        result.push(record);
                                    } else {
                                        missingRecordListener?.(
                                            this,
                                            fieldName,
                                            relationModel,
                                            recordID
                                        );
                                    }
                                }
                            }
                            return immutableArray(result, updateErrorMessage);
                        },
                        set: function (values) {
                            this.update({ [fieldName]: values });
                        },
                        enumerable: true,
                    });
                } else if (field.type === "many2one") {
                    Object.defineProperty(ModelRecordClass.prototype, fieldName, {
                        get: function () {
                            const id = this[RAW_SYMBOL][fieldName];
                            if (!id) {
                                return undefined;
                            }
                            const record = this[STORE_SYMBOL].getById(relationModel, id);
                            if (!record) {
                                missingRecordListener?.(this, fieldName, relationModel, id);
                            }
                            return record;
                        },
                        set: function (newValue) {
                            this.update({ [fieldName]: newValue });
                        },
                        enumerable: true,
                    });
                }
            }
        }
        if (excludedLazyGetters.length > 0) {
            ModelRecordClass.excludedLazyGetters = [
                ...ModelRecordClass.excludedLazyGetters,
                ...excludedLazyGetters,
            ];
        }
    }
    for (const setupFn of modelClassSetupFns) {
        setupFn();
    }
}
export function createExtraField(record, extraFields, serverData, vals) {
    if (!extraFields?.length) {
        return;
    }
    if (!serverData) {
        // Assign the value to the instance (not in raw data)
        for (let i = 0; i < extraFields.length; i++) {
            const field = extraFields[i];
            record[field] = vals[field];
        }
        return;
    }
    // Create raw data shortcuts getter for the given fields
    for (let i = 0; i < extraFields.length; i++) {
        const fieldName = extraFields[i];
        if (fieldName in record) {
            continue;
        }
        Object.defineProperty(record, fieldName, {
            get: function () {
                const value = this[RAW_SYMBOL][fieldName];
                if (Array.isArray(value)) {
                    return immutableArray(value, `The '${fieldName}' array cannot be modified`);
                }
                return value;
            },
            set: function (newValue) {
                throw new Error(`${fieldName} is read-only`);
            },
            enumerable: true,
        });
    }
}

function immutableArray(arr, message) {
    return new Proxy(arr, {
        set(target, prop, value) {
            throw new Error(message);
        },
        deleteProperty(target, prop) {
            throw new Error(message);
        },
        defineProperty(target, prop, descriptor) {
            throw new Error(message);
        },
        get(target, prop, receiver) {
            return Reflect.get(target, prop, receiver);
        },
    });
}
