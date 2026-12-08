import { describe, expect, test } from "@odoo/hoot";
import { defineMailModels, start } from "@mail/../tests/mail_test_helpers";
import { DiscussUpgradePlugin } from "@mail/core/common/upgrade/upgrade_plugin";
import { toRawValue } from "@mail/utils/common/local_storage";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { session } from "@web/session";

describe.current.tags("desktop");
defineMailModels();

test("upgrade fetches server version when missing from session", async () => {
    // e.g. /scoped_app or /documents/<token>: frontend bundles, no session info
    patchWithCleanup(DiscussUpgradePlugin.prototype, {
        setup() {
            delete session.server_version_info;
            super.setup();
        },
    });
    onRpc("/web/webclient/version_info", () => {
        expect.step("version_info");
        return { server_version_info: [99, 9] };
    });
    await start();
    expect.verifySteps(["version_info"]);
    expect(localStorage.getItem("discuss.upgrade.version")).toBe(toRawValue("99.9.1"));
});
