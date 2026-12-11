// @odoo-module ignore
/* eslint-disable no-restricted-globals */
/* eslint-disable no-undef */

const cacheName = "odoo-pos-cache";
// POS pages embed the session of their database: one cache per database, see cachedPosPage
const pageCachePrefix = "odoo-pos-pages-";
const NETWORK_TIMEOUT = 2000;

/**
 * Config id targeted by a POS page URL: /pos/ui/<config_id>[/...] or the legacy
 * /pos/ui?config_id=<config_id> and /pos/web?config_id=<config_id> routes.
 */
const getPosConfigId = (url) => {
    const { pathname, searchParams } = new URL(url, self.location.origin);
    const configId = pathname.match(/^\/pos\/ui\/(\d+)(?:\/|$)/)?.[1];
    if (configId) {
        return configId;
    }
    return /^\/pos\/(ui|web)\/?$/.test(pathname) ? searchParams.get("config_id") : null;
};

const offlinePage = () =>
    new Response("Offline - Page not cached", {
        status: 503,
        statusText: "Service Unavailable",
        headers: { "Content-Type": "text/plain" },
    });

/**
 * Cached POS page of the requested config. Nothing tells which database a navigation belongs
 * to (the session cookie is not readable): once this browser has pages of several databases,
 * serving any of them may boot the wrong one.
 */
const cachedPosPage = async (request) => {
    const configId = getPosConfigId(request.url);
    const pageCacheNames = (await caches.keys()).filter((name) => name.startsWith(pageCachePrefix));
    if (!configId || pageCacheNames.length !== 1) {
        return null;
    }
    const cache = await caches.open(pageCacheNames[0]);
    const configRequests = (await cache.keys()).filter(
        (cached) => getPosConfigId(cached.url) === configId
    );
    // Another sub-route or query string of the same config, preferably without query string
    const similarRequest =
        configRequests.find((cached) => !new URL(cached.url).search) || configRequests[0];
    return (await cache.match(request)) || (similarRequest && (await cache.match(similarRequest)));
};

const navigationRespond = async (request) => {
    // Network only, whatever the status: the cached page embeds a session, a CSRF token and
    // asset URLs that may be outdated, it is only a fallback for an unreachable server
    try {
        return await fetch(request);
    } catch {
        return (await cachedPosPage(request)) || offlinePage();
    }
};

const cacheResponse = async (request, networkPromise) => {
    try {
        const response = await networkPromise;
        // A server error, e.g. a 502 while the server restarts, keeps the cached copy
        if (response.ok) {
            // Cloned before the response is consumed by the page
            const responseCopy = response.clone();
            await (await caches.open(cacheName)).put(request, responseCopy);
        }
    } catch {
        // Offline: the cached copy stays as is
    }
};

const fetchCacheRespond = async (request, networkPromise) => {
    const cachedResponse = await (await caches.open(cacheName)).match(request);
    if (!cachedResponse) {
        return networkPromise.catch(offlinePage);
    }
    // On a degraded network, serve the cached copy instead of waiting for the browser to give up
    const timeout = new Promise((resolve, reject) =>
        setTimeout(() => reject(new Error("Network timeout")), NETWORK_TIMEOUT)
    );
    try {
        const response = await Promise.race([networkPromise, timeout]);
        return response.ok ? response : cachedResponse;
    } catch {
        return cachedResponse;
    }
};

const precache = async (urls, database) => {
    const cache = await caches.open(cacheName);
    const pageCache = database && (await caches.open(`${pageCachePrefix}${database}`));
    await Promise.all(
        urls.map(async (url) => {
            // A POS page of an unknown database must never be served offline
            const targetCache = getPosConfigId(url) ? pageCache : cache;
            try {
                await targetCache?.add(url);
            } catch (error) {
                console.warn("[ServiceWorker] Failed to cache resource:", url, error);
            }
        })
    );
};

self.addEventListener("activate", (event) => {
    const removeLegacyPages = async () => {
        // POS pages used to be cached with the other resources, whatever their database
        const cache = await caches.open(cacheName);
        const pageRequests = (await cache.keys()).filter((request) => getPosConfigId(request.url));
        await Promise.all(pageRequests.map((request) => cache.delete(request)));
    };
    event.waitUntil(removeLegacyPages());
});

self.addEventListener("fetch", (event) => {
    const url = event.request.url;

    // Ignore Chrome extensions and dataset. Dataset will be cached in indexedDB.
    if (
        url.includes("extension") ||
        url.includes("web/dataset") ||
        url.includes("Cashdro3WS/index3.php") ||
        event.request.headers.get("X-No-SW-Cache") ||
        event.request.method !== "GET"
    ) {
        return;
    }

    if (event.request.mode === "navigate") {
        // POS pages are cached per database by precache, not here
        event.respondWith(navigationRespond(event.request));
        return;
    }

    const networkPromise = fetch(event.request);
    // Registered first, so that the response is cloned before being consumed, and synchronously,
    // so that the worker stays alive to cache a response arriving after the timeout
    event.waitUntil(cacheResponse(event.request, networkPromise));
    event.respondWith(fetchCacheRespond(event.request, networkPromise));
});

// Handle notification
self.addEventListener("message", (event) => {
    const { urlsToCache, database } = event.data;
    if (urlsToCache) {
        precache(urlsToCache, database);
    }
});
