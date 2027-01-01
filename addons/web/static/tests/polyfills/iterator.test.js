import { describe, expect, test } from "@odoo/hoot";

import { helpers } from "@web/polyfills/iterator";

describe.current.tags("headless");

const values = () => new Set([1, 2, 3]).values();
const isOdd = (x) => x % 2 === 1;

test("iterator helpers", () => {
    expect(helpers.find.call(values(), (x) => x > 1)).toBe(2);
    expect(helpers.find.call(values(), (x) => x > 3)).toBe(undefined);
    expect(helpers.some.call(values(), isOdd)).toBe(true);
    expect(helpers.every.call(values(), isOdd)).toBe(false);
    expect([...helpers.filter.call(values(), isOdd)]).toEqual([1, 3]);
    expect([...helpers.map.call(values(), (x) => x * 10)]).toEqual([10, 20, 30]);
    expect([...helpers.flatMap.call(values(), (x) => [x, x])]).toEqual([1, 1, 2, 2, 3, 3]);
    expect(helpers.reduce.call(values(), (acc, x) => acc + x, 0)).toBe(6);
    const seen = [];
    helpers.forEach.call(values(), (x) => seen.push(x));
    expect(seen).toEqual([1, 2, 3]);
});

test("iterator drop, take and toArray", () => {
    expect([...helpers.drop.call(values(), 1)]).toEqual([2, 3]);
    expect([...helpers.take.call(values(), 2)]).toEqual([1, 2]);
    expect([...helpers.take.call(values(), 0)]).toEqual([]);
    expect(helpers.toArray.call(values())).toEqual([1, 2, 3]);
});
