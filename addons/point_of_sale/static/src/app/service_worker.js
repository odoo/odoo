// @odoo-module ignore
/* eslint-disable no-restricted-globals */
/* eslint-disable no-undef */

const cacheName = "odoo-pos-cache";

const fetchCacheRespond = async (event) => {
    const cache = await caches.open(cacheName);
    try {
        const response = await fetch(event.request);
        // Cross-origin scripts loaded without CORS (e.g. the Stripe terminal SDK) are opaque
        if (response.ok || response.type === "opaque") {
            cache.put(event.request, response.clone());
        }
        return response;
    } catch {
        const configId = new URL(event.request.url).pathname.match(/^\/pos\/ui\/(\d+)\//)?.[1];
        const cachedResponse =
            (await cache.match(event.request)) ||
            (configId && (await cache.match(`/pos/ui/${configId}`)));
        return cachedResponse || Response.error();
    }
};

const cacheResources = async (event) => {
    const url = event.request.url;

    try {
        const cache = await caches.open(cacheName);
        await cache.add(url);
    } catch (error) {
        console.info("Failed to cache resource", url, error);
    }
};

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

    event.respondWith(fetchCacheRespond(event));
});

// Handle notification
self.addEventListener("message", (event) => {
    const data = event.data;
    if (data.urlsToCache) {
        for (const url of data.urlsToCache) {
            cacheResources({ request: { url } });
        }
    }
});
