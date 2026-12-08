import { registry } from "@web/core/registry";
import { upgradeFrom } from "./upgrade_helpers";
import { getCurrentLocalStorageVersion, LocalStorageEntry } from "@mail/utils/common/local_storage";
import { parseVersion } from "@mail/utils/common/misc";
import { onWillStart, Plugin, usePlugin } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { services } from "@web/core/services";
import { session } from "@web/session";

export class DiscussUpgradePlugin extends Plugin {
    setup() {
        onWillStart(async () => {
            if (!session.server_version_info) {
                const { server_version_info } = await rpc("/web/webclient/version_info");
                session.server_version_info = server_version_info;
            }
            const lse = new LocalStorageEntry("discuss.upgrade.version");
            const oldVersion = lse.get() ?? "1.0";
            const currentVersion = getCurrentLocalStorageVersion();
            lse.set(currentVersion);
            if (parseVersion(oldVersion).isLowerThan(currentVersion)) {
                upgradeFrom(oldVersion);
            }
        });
    }
}

services.add(DiscussUpgradePlugin);

/**
 * -----------------------------------------------------------------------------
 * @todo owl3 migration
 * temporary - to remove when all use of the discuss.upgrade service are removed
 * -----------------------------------------------------------------------------
 */
registry.category("services").add("discuss.upgrade", {
    start() {
        return usePlugin(DiscussUpgradePlugin);
    },
});
