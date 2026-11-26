/** The command palette entry of translate mode. */
import { after, describe, expect, test } from "@odoo/hoot";
import { registry } from "@web/core/registry";
import { translateMode } from "@test_translation_mode/core/mode";

describe.current.tags("headless");

/**
 * @param {{ debug: string, searchValue?: string }} params
 * @returns {string[]} the names of the commands offered
 */
function getCommands({ debug, searchValue = "" }) {
    const provider = registry.category("command_provider").get("translate_mode");
    return provider.provide({ debug }, { searchValue }).map((command) => command.name);
}

test("outside of debug mode, the command is offered only when searched for", () => {
    expect(getCommands({ debug: "" })).toEqual([]);
    // The search is trimmed and case-insensitive.
    expect(getCommands({ debug: "", searchValue: " Trans" })).toEqual(["Activate translate mode"]);
    expect(getCommands({ debug: "1" })).toEqual(["Activate translate mode"]);
});

test("translate mode can be deactivated when only the session is in it", () => {
    translateMode.active = true;
    after(() => (translateMode.active = false));
    // The URL of the page has no debug mode.
    expect(getCommands({ debug: "" })).toEqual(["Deactivate translate mode"]);
});
