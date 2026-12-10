import { proxy, signal, useEffect } from "@odoo/owl";
import { ConnectionLostError } from "@web/core/network/rpc";
import { KeepLast } from "@web/core/utils/concurrency";
import { couldBeScrollableY } from "@web/core/utils/scrolling";

function getScrollParent(el) {
    for (let node = el.parentElement; node; node = node.parentElement) {
        if (couldBeScrollableY(node)) {
            return node;
        }
    }
    return null;
}

export function useInfiniteScroll({
    batchSize,
    getKey,
    fetch,
    onBatch,
    isEnabled = () => true,
    store,
}) {
    const listEndRef = signal.ref();
    const state = proxy({ isLoading: false, failedKey: null });

    const cursor = store || proxy({});
    cursor.offsetByKey ??= {};
    cursor.totalByKey ??= {};
    cursor.doneByKey ??= {};
    const keepLast = new KeepLast();

    let currentBatch = null;

    function _hasMore(key) {
        if (!isEnabled() || cursor.doneByKey[key]) {
            return false;
        }
        const total = cursor.totalByKey[key];
        return total === undefined || (cursor.offsetByKey[key] || 0) < total;
    }

    function canLoadMore() {
        const key = getKey();
        return state.failedKey !== key && _hasMore(key);
    }

    async function _loadBatch(key, batch) {
        try {
            const offset = cursor.offsetByKey[key] || 0;
            const { records, total } = await keepLast.add(fetch({ key, offset, limit: batchSize }));
            await onBatch?.(records);
            if (currentBatch === batch) {
                cursor.offsetByKey[key] = offset + records.length;
                if (total !== undefined) {
                    cursor.totalByKey[key] = total;
                }
                if (!records.length || records.length < batchSize) {
                    cursor.doneByKey[key] = true;
                }
            }
            return records;
        } catch (error) {
            if (currentBatch === batch) {
                state.failedKey = key;
            }
            if (error instanceof ConnectionLostError) {
                return [];
            }
            throw error;
        } finally {
            if (currentBatch === batch) {
                currentBatch = null;
                state.isLoading = false;
            }
        }
    }

    function load() {
        const key = getKey();
        if (currentBatch?.key === key) {
            return currentBatch.promise;
        }
        if (!_hasMore(key)) {
            return Promise.resolve([]);
        }
        currentBatch = { key };
        state.isLoading = true;
        state.failedKey = null;
        currentBatch.promise = _loadBatch(key, currentBatch);
        return currentBatch.promise;
    }

    function reset({ clearOffsets = false } = {}) {
        if (currentBatch) {
            // Adding a newer promise to the KeepLast drops the reply of the pending fetch.
            keepLast.add(Promise.resolve());
            currentBatch = null;
            state.isLoading = false;
        }
        state.failedKey = null;
        if (clearOffsets) {
            cursor.offsetByKey = {};
            cursor.totalByKey = {};
            cursor.doneByKey = {};
        }
    }

    useEffect(() => {
        const el = listEndRef();
        if (!el || state.isLoading || !canLoadMore()) {
            return;
        }
        // A new observer reports the current visibility, so a batch too short to fill the
        // list loads the next one.
        const observer = new IntersectionObserver(
            ([entry]) => {
                if (entry.isIntersecting && canLoadMore()) {
                    load();
                }
            },
            { root: getScrollParent(el), rootMargin: "0px 0px 50% 0px" }
        );
        observer.observe(el);
        return () => observer.disconnect();
    });

    return { listEndRef, state, canLoadMore, load, reset };
}
