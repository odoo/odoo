// ! WARNING: this module cannot depend on modules not ending with ".hoot" (except libs) !

const { loader } = odoo;

/**
 * @param {string} moduleName
 * @param {Record<string, unknown>} mockModules
 */
function startWithMockModules(moduleName, mockModules) {
    const addedModules = new Set();
    const originalModules = new Map();
    const mockModuleEntries = Object.entries(mockModules);
    for (const [name, mockModule] of mockModuleEntries) {
        if (loader.modules.has(name)) {
            originalModules.set(name, loader.modules.get(name));
        } else {
            addedModules.add(name);
        }
        loader.modules.set(name, mockModule);
    }

    const result = loader.startModule(moduleName);

    for (const [name, originalModule] of originalModules) {
        loader.modules.set(name, originalModule);
    }
    for (const name of addedModules) {
        loader.modules.delete(name);
    }

    return result;
}

/**
 * @param {Promise<unknown>} promise
 * @param {() => void} forget
 */
function forgetIfPendingAfterTest(promise, forget) {
    let isPending = true;
    const onSettled = () => (isPending = false);
    promise.then(onSettled, onSettled);
    // Forget a promise pending at the end of its test: Hoot never settles its fetch.
    after(() => {
        if (isPending) {
            forget();
        }
    });
}

//-----------------------------------------------------------------------------
// Exports
//-----------------------------------------------------------------------------

/**
 * Browser module needs to be mocked to patch the `location` global object since
 * it can't be directly mocked on the window object.
 *
 * @param {string} name
 */
export function mockAssetsFactory(name) {
    return function mockAssets() {
        if (loader.modules.has(name)) {
            return loader.modules.get(name);
        }
<<<<<<< b7ca76211d36a0288a334dbd0ad21067546aec2b
        return startWithMockModules(name, { "@web/session": { session: {} } });
||||||| 77a5a7171157d688ca7b450ab7116cb23b9259d9
        const assetsModule = startWithMockModules(name, { "@web/session": { session: {} } });
        const { assets } = assetsModule;
        const { getBundle } = assets;
        assets.getBundle = function mockGetBundle(bundleName) {
            const { globalCache } = assets;
            const isCached = globalCache.has(bundleName);
            const promise = getBundle(bundleName);
            if (!isCached) {
                let isPending = true;
                const onSettled = () => (isPending = false);
                promise.then(onSettled, onSettled);
                // Remove a bundle pending at the end of its test: Hoot never settles its fetch.
                after(() => {
                    if (isPending && globalCache.get(bundleName) === promise) {
                        globalCache.delete(bundleName);
                    }
                });
            }
            return promise;
        };
        return assetsModule;
=======
        const assetsModule = startWithMockModules(name, { "@web/session": { session: {} } });
        const { assets } = assetsModule;
        const { getBundle } = assets;
        assets.getBundle = function mockGetBundle(bundleName) {
            const { globalCache } = assets;
            const isCached = globalCache.has(bundleName);
            const promise = getBundle(bundleName);
            if (!isCached) {
                forgetIfPendingAfterTest(promise, () => {
                    if (globalCache.get(bundleName) === promise) {
                        globalCache.delete(bundleName);
                    }
                });
            }
            return promise;
        };
        return assetsModule;
>>>>>>> 34b23ffe6cfa5e4589d588a094f4ce0139d26713
    };
}

/**
 * @param {string} name
 */
export function mockEmojiLoaderFactory(name) {
    return function mockEmojiLoader() {
        if (loader.modules.has(name)) {
            return loader.modules.get(name);
        }
        const emojiLoaderModule = loader.startModule(name);
        const { emojiLoader } = emojiLoaderModule;
        const { load } = emojiLoader;
        emojiLoader.load = function mockLoad() {
            const isLoading = Boolean(emojiLoader._loadingPromise);
            const promise = load.call(emojiLoader, ...arguments);
            if (!isLoading) {
                forgetIfPendingAfterTest(promise, () => {
                    if (emojiLoader._loadingPromise === promise) {
                        emojiLoader._loadingPromise = null;
                    }
                });
            }
            return promise;
        };
        return emojiLoaderModule;
    };
}
