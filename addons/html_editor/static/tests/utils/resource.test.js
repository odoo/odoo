import { withSequence } from "@html_editor/utils/resource";
import { describe, test, expect } from "@odoo/hoot";

describe.current.tags("desktop");

test("withSequence throws if sequenceNumber is not a number", () => {
    for (const value of [undefined, null, "bonjour", { random: "object" }, true, false]) {
        expect(() => {
            withSequence(value, { a: "resource" });
        }).toThrow();
    }
});
