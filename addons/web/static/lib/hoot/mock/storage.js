/** @odoo-module */

//-----------------------------------------------------------------------------
// Global
//-----------------------------------------------------------------------------

const {
    Object: { defineProperty: $defineProperty, keys: $keys },
    StorageEvent,
    String,
} = globalThis;

//-----------------------------------------------------------------------------
// Internal
//-----------------------------------------------------------------------------

/**
 * @param {MockStorage} storageArea
 * @param {string | null} key
 * @param {string | null} oldValue
 * @param {string | null} newValue
 */
function dispatchStorageEvent(storageArea, key, oldValue, newValue) {
    const event = new StorageEvent("storage", { key, newValue, oldValue });
    // 'storageArea' only accepts actual 'Storage' instances in the event init
    $defineProperty(event, "storageArea", { value: storageArea });
    window.dispatchEvent(event);
}

//-----------------------------------------------------------------------------
// Exports
//-----------------------------------------------------------------------------

/**
 * Empties the given storage without dispatching any event.
 *
 * @param {MockStorage} storage
 */
export function cleanupStorage(storage) {
    for (const key in storage) {
        delete storage[key];
    }
}

export class MockStorage {
    get length() {
        return $keys(this).length;
    }

    /** @type {typeof Storage.prototype.clear} */
    clear() {
        if (!this.length) {
            return;
        }
        cleanupStorage(this);
        dispatchStorageEvent(this, null, null, null);
    }

    /** @type {typeof Storage.prototype.getItem} */
    getItem(key) {
        key = String(key);
        return this[key] ?? null;
    }

    /** @type {typeof Storage.prototype.key} */
    key(index) {
        return $keys(this).at(index);
    }

    /** @type {typeof Storage.prototype.removeItem} */
    removeItem(key) {
        key = String(key);
        const oldValue = this.getItem(key);
        delete this[key];
        dispatchStorageEvent(this, key, oldValue, null);
    }

    /** @type {typeof Storage.prototype.setItem} */
    setItem(key, value) {
        key = String(key);
        value = String(value);
        const oldValue = this.getItem(key);
        this[key] = value;
        dispatchStorageEvent(this, key, oldValue, value);
    }
}
