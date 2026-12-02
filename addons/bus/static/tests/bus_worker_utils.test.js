import { describe, expect, test } from "@odoo/hoot";
import { BoundedSet } from "@bus/workers/bus_worker_utils";

describe.current.tags("headless");

describe("BoundedSet", () => {
    test("constructor enforces maxSize on initial iterable", () => {
        const set = new BoundedSet(2, [1, 2, 3, 4]);
        expect(set.size).toBe(2);
        expect([...set]).toEqual([3, 4]);
    });

    test("add evicts the oldest item when full", () => {
        const set = new BoundedSet(2);
        set.add(1).add(2).add(3);
        expect(set.size).toBe(2);
        expect([...set]).toEqual([2, 3]);
    });
});
