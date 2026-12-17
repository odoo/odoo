import { describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { getStorageEngine } from "@point_of_sale/app/storage_next/engine";

/** A sessionStorage in memory */
class FakeStorage {
    constructor(values = {}) {
        this.values = { ...values };
    }
    getItem(key) {
        return key in this.values ? this.values[key] : null;
    }
    setItem(key, value) {
        this.values[key] = String(value);
    }
}

describe.current.tags("headless");

test("legacy without URL parameter nor system parameter", () => {
    expect(
        getStorageEngine({ search: "", storage: new FakeStorage(), serverValue: undefined })
    ).toBe("legacy");
});

test("the system parameter chooses the engine", () => {
    expect(getStorageEngine({ search: "", storage: new FakeStorage(), serverValue: "new" })).toBe(
        "new"
    );
});

test("the URL parameter wins over the system parameter and is kept for the tab", () => {
    const storage = new FakeStorage();
    expect(getStorageEngine({ search: "?pos_storage=new", storage, serverValue: "legacy" })).toBe(
        "new"
    );
    // After a navigation the URL has lost the parameter: the tab keeps it
    expect(getStorageEngine({ search: "", storage, serverValue: "legacy" })).toBe("new");
    // And it can be switched back from the URL
    expect(getStorageEngine({ search: "?pos_storage=legacy", storage, serverValue: "new" })).toBe(
        "legacy"
    );
});

test("an unknown value falls back on legacy, with a warning", () => {
    patch(console, { warn: () => expect.step("warn") });
    // An unknown URL value is ignored: the system parameter applies
    expect(
        getStorageEngine({
            search: "?pos_storage=sqlite",
            storage: new FakeStorage(),
            serverValue: "new",
        })
    ).toBe("new");
    expect.verifySteps([]);
    // An unknown system parameter falls back on legacy
    expect(getStorageEngine({ search: "", storage: new FakeStorage(), serverValue: "idb" })).toBe(
        "legacy"
    );
    expect.verifySteps(["warn"]);
});

test("an unavailable storage only disables the development override", () => {
    const broken = {
        getItem() {
            throw new Error("SecurityError");
        },
        setItem() {
            throw new Error("SecurityError");
        },
    };
    expect(
        getStorageEngine({ search: "?pos_storage=new", storage: broken, serverValue: "legacy" })
    ).toBe("legacy");
});
