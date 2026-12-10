/* global posmodel */

import { run } from "@point_of_sale/../tests/generic_helpers/utils";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";

const originalFetch = window.fetch;
const originalSend = XMLHttpRequest.prototype.send;
const originalConsoleError = console.error;
const OFFLINE_MODE_KEY = "pos.tests.offline_mode";
const OFFLINE_CACHE_NAME = "odoo-pos-cache";
const OFFLINE_RELOAD_ERROR_HANDLER = "pos-tests-offline-reload";

const navigatorPrototype = Object.getPrototypeOf(window.navigator);
const originalNavigatorOnLine =
    navigatorPrototype && Object.getOwnPropertyDescriptor(navigatorPrototype, "onLine");
const originalNavigatorSendBeacon =
    navigatorPrototype && Object.getOwnPropertyDescriptor(navigatorPrototype, "sendBeacon");

/**
 * Utility functions to simulate offline/online mode in tests. The offline mode is persisted through page reloads
 * in the same browser tab, allowing to test the behavior of the application when reloading while being offline.
 */
function persistOfflineState(enabled) {
    if (enabled) {
        sessionStorage.setItem(OFFLINE_MODE_KEY, "1");
    } else {
        sessionStorage.removeItem(OFFLINE_MODE_KEY);
    }
}

// The error service handles a ConnectionLostError rejection asynchronously, too late to
// prevent the browser from reporting it, which fails the tour.
function preventConnectionLostRejection(event) {
    if (event.reason instanceof ConnectionLostError) {
        event.preventDefault();
    }
}

function applyOfflineOverrides() {
    window.addEventListener("unhandledrejection", preventConnectionLostRejection);
    Object.defineProperty(navigatorPrototype, "onLine", {
        configurable: true,
        get: () => false,
    });
    Object.defineProperty(navigatorPrototype, "sendBeacon", {
        configurable: true,
        value: () => false,
    });
    window.dispatchEvent(new Event("offline"));

    // Simulates the service worker's fetchCacheRespond when the network is unavailable.
    // Mirrors the same filtering logic as service_worker.js fetch listener.
    window.fetch = async (...args) => {
        const request = args[0] instanceof Request ? args[0] : new Request(...args);
        const url = request.url;

        if (
            url.includes("extension") ||
            url.includes("web/dataset") ||
            url.includes("Cashdro3WS/index3.php") ||
            request.method !== "GET"
        ) {
            throw new ConnectionLostError(url);
        }

        const cache = await caches.open(OFFLINE_CACHE_NAME);
        const cachedResponse = await cache.match(request);
        if (cachedResponse) {
            return cachedResponse;
        }

        throw new ConnectionLostError(url);
    };

    XMLHttpRequest.prototype.send = () => {
        throw new ConnectionLostError();
    };

    console.error = (...args) => {
        const message = args[0] instanceof Error ? args[0].message : args[0];
        if (typeof message === "string" && message.includes("ConnectionLostError")) {
            console.info("Connection lost error handled in offline mode:", ...args);
        } else {
            originalConsoleError.apply(console, args);
        }
    };
}

function restoreOnlineOverrides() {
    window.removeEventListener("unhandledrejection", preventConnectionLostRejection);
    registry.category("error_handlers").remove(OFFLINE_RELOAD_ERROR_HANDLER);
    Object.defineProperty(navigatorPrototype, "onLine", originalNavigatorOnLine);
    Object.defineProperty(navigatorPrototype, "sendBeacon", originalNavigatorSendBeacon);
    window.fetch = originalFetch;
    XMLHttpRequest.prototype.send = originalSend;
    console.error = originalConsoleError;
    window.dispatchEvent(new Event("online"));
}

if (sessionStorage.getItem(OFFLINE_MODE_KEY) === "1") {
    registry
        .category("error_handlers")
        .add(
            OFFLINE_RELOAD_ERROR_HANDLER,
            ({ originalError }) => originalError instanceof ConnectionLostError,
            { sequence: 0 }
        );
    applyOfflineOverrides();
}

export function setOfflineMode(doNotShownPopup = false) {
    return run(() => {
        persistOfflineState(true);
        applyOfflineOverrides();
        if (doNotShownPopup) {
            posmodel.data.network.warningTriggered = true;
        }
    }, "Offline mode is now enabled");
}

export function setOnlineMode() {
    return run(async ({ waitUntil }) => {
        persistOfflineState(false);
        restoreOnlineOverrides();
        await waitUntil(() => !posmodel.data.network.offline, { timeout: 10000 });
    }, "Offline mode is now disabled");
}
