import { registry } from "@web/core/registry";
import { session } from "@web/session";

export class CheckIdentityTimeout {

    constructor(env, services) {
        this.env = env;
        this.setup(env, services);
    }

    setup(env, services) {
        this.checkIdentityService = services["check_identity"];
        this.busService = services["bus_service"];
        this.presenceService = services["presence"];
        this.inactivityTimer;

        // Inactivity: Set a timer after which the check identity automatically appear.
        if (session.lock_timeout_inactivity) {
            // Start the bus to be able to send inactivities / presences
            // The worker starts asynchronously: a message sent before is dropped.
            this.busService.start().then(() => this.updatePresence());
            // A closed socket sets the next identity check: send a presence on each (re)connection.
            this.busService.addEventListener("BUS:CONNECT", () => this.updatePresence());
            this.busService.addEventListener("BUS:RECONNECT", () => this.updatePresence());

            this.presenceService.bus.addEventListener("presence", () => {
                if (!this.checkIdentityService.identityCheckPromise) {
                    clearTimeout(this.inactivityTimer);
                    this.startInactivityTimer();
                }
            });

            this.startInactivityTimer();
        }
    }

    updatePresence() {
        this.busService.send("update_presence",
            { inactivity_period: this.presenceService.getInactivityPeriod() }
        );
    }

    startInactivityTimer() {
        this.inactivityTimer = setTimeout(
            async () => {
                if (this.presenceService.getInactivityPeriod() >= session.lock_timeout_inactivity * 1000) {
                    // Send the fact the user is away to the server.
                    this.updatePresence();
                    // Display the check identity dialog
                    await this.checkIdentityService.run();
                }
                this.startInactivityTimer();
            },
            session.lock_timeout_inactivity * 1000 - this.presenceService.getInactivityPeriod(),
        );
    }

}

/**
 * Check Identity TimeoutService
 *
 * Manages global identity check logic:
 * - Listens for inactivity via presence service
 *
 * @type {Object}
 * @property {string[]} dependencies Services this one relies on: ["check_identity", "bus_service", "presence"]
 * @method start
 * @param {Object} env OWL environment
 * @param {Object} deps Injected services: check_identity, bus_service, presence
 */
export const checkIdentityTimeoutService = {
    dependencies: ["check_identity", "bus_service", "presence"],

    start(env, services) {
        return new CheckIdentityTimeout(env, services);
    },
};

registry.category("services").add("check_identity_timeout", checkIdentityTimeoutService);
