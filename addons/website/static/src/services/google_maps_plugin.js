/* eslint-disable no-async-promise-executor, no-unused-expressions */

import { Plugin, markup, usePlugin } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";

/**
 * Initializes the Google Maps JavaScript API using the dynamic library import
 * bootstrap pattern. Libraries (e.g. "maps", "places", "marker") are loaded
 * lazily via `google.maps.importLibrary()` at each call site.
 *
 * @param {string} key - The Google Maps API key
 * @see https://developers.google.com/maps/documentation/javascript/load-maps-js-api#dynamic-library-import
 */
function initGoogleMapsAPI(key) {
    ((g) => {
        var h,
            a,
            k,
            p = "The Google Maps JavaScript API",
            c = "google",
            l = "importLibrary",
            q = "__ib__",
            m = document,
            b = window;
        b = b[c] || (b[c] = {});
        var d = b.maps || (b.maps = {}),
            r = new Set(),
            e = new URLSearchParams(),
            u = () =>
                h ||
                (h = new Promise(async (f, n) => {
                    await (a = m.createElement("script"));
                    e.set("libraries", [...r] + "");
                    for (k in g) {
                        e.set(
                            k.replace(/[A-Z]/g, (t) => "_" + t[0].toLowerCase()),
                            g[k]
                        );
                    }
                    e.set("callback", c + ".maps." + q);
                    a.src = `https://maps.${c}apis.com/maps/api/js?` + e;
                    d[q] = f;
                    a.onerror = () => (h = n(Error(p + " could not load.")));
                    a.nonce = m.querySelector("script[nonce]")?.nonce || "";
                    m.head.append(a);
                }));
        d[l]
            ? console.warn(p + " only loads once. Ignoring:", g)
            : (d[l] = (f, ...n) => r.add(f) && u().then(() => d[l](f, ...n)));
    })({
        key: key,
        v: "weekly",
    });
}

export class GoogleMapsPlugin extends Plugin {
    #notification = usePlugin(NotificationPlugin);
    #gMapsAPIKeyProm;
    #gMapsAPILoading;
    #bootstrapLoadedKey;

    /**
     * @param {boolean} [refetch=false]
     */
    async getGMapsAPIKey(refetch) {
        if (refetch || !this.#gMapsAPIKeyProm) {
            this.#gMapsAPIKeyProm = new Promise(async (resolve) => {
                const data = await rpc("/website/google_maps_api_key");
                resolve(JSON.parse(data).google_maps_api_key || "");
            });
        }
        return this.#gMapsAPIKeyProm;
    }

    /**
     * @param {boolean} [editableMode=false]
     * @param {boolean} [refetch=false]
     */
    async loadGMapsAPI(editableMode, refetch) {
        // Note: only need refetch to reload a configured key and load
        // the library. If the library was loaded with a correct key and
        // that the key changes meanwhile... it will not work but we can
        // agree the user can bother to reload the page when they are
        // notified.
        if (refetch || !this.#gMapsAPILoading) {
            this.#gMapsAPILoading = new Promise(async (resolve) => {
                const key = await this.getGMapsAPIKey(refetch);

                if (key) {
                    if (this.#bootstrapLoadedKey && this.#bootstrapLoadedKey !== key) {
                        this.#notification.add(
                            _t(
                                "Google Maps configuration has changed. Please reload the page for changes to take effect."
                            ),
                            {
                                type: "warning",
                                sticky: true,
                            }
                        );
                        resolve(false);
                        return;
                    }
                    if (!this.#bootstrapLoadedKey) {
                        initGoogleMapsAPI(key);
                        this.#bootstrapLoadedKey = key;
                    }
                    resolve(key);
                } else {
                    if (!editableMode && user.isAdmin) {
                        const message = _t("Cannot load Google Maps.");
                        const urlTitle = _t("Check your configuration.");
                        this.#notification.add(
                            markup`<div>
                                <span>${message}</span><br/>
                                <a href="/odoo/action-website.action_website_configuration">${urlTitle}</a>
                            </div>`,
                            { type: "warning", sticky: true }
                        );
                    }
                    resolve(false);
                }
            });
        }
        return this.#gMapsAPILoading;
    }

    /**
     * Send a request to the Google Maps API to test the validity of the given
     * API key. Return an object with the error message if any, and a boolean
     * that is true if the response from the API had a status of 200.
     *
     * Note: The response will be 200 so long as the API key has billing, Static
     * API and Javascript API enabled. However, for our purposes, we also need
     * the Places API enabled. To deal with that case, we perform a nearby
     * search immediately after validation. If it fails, the error is handled
     * and the dialog is re-opened.
     * @see nearbySearch
     * @see notifyGMapsError
     *
     * @param {string} key
     * @returns {Promise<ApiKeyValidation>}
     */
    async validateGMapsApiKey(key) {
        if (key) {
            try {
                const response = await this.fetchGoogleMaps(key);
                const isValid = response.status === 200;
                return {
                    isValid,
                    message: isValid
                        ? undefined
                        : _t(
                              "Invalid API Key. The following error was returned by Google: %(error)s",
                              { error: await response.text() }
                          ),
                };
            } catch {
                return {
                    isValid: false,
                    message: _t("Check your connection and try again"),
                };
            }
        } else {
            return { isValid: false };
        }
    }

    /**
     * Send a request to the Google Maps API, using the given API key, so as to
     * get a response which can be used to test the validity of said key.
     * This method is set apart so it can be overridden for testing.
     *
     * @param {string} key
     * @returns {Promise<{ status: number }>}
     */
    async fetchGoogleMaps(key) {
        return await fetch(
            `https://maps.googleapis.com/maps/api/staticmap?center=belgium&size=10x10&key=${encodeURIComponent(
                key
            )}`
        );
    }
}

services.add(GoogleMapsPlugin);

/**
 * ----------------------------------------------------------------------------
 * @todo owl3 migration
 * Temporary - to remove when all uses of the "google_maps" service are
 * removed
 * ----------------------------------------------------------------------------
 */
registry.category("services").add("google_maps", {
    dependencies: ["notification"],
    start() {
        return usePlugin(GoogleMapsPlugin);
    },
});
