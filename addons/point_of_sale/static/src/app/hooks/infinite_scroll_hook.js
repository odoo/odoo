import { proxy, signal, useEffect } from "@odoo/owl";
import { ConnectionLostError } from "@web/core/network/rpc";
import { couldBeScrollableY } from "@web/core/utils/scrolling";

function getScrollParent(el) {
    for (let node = el.parentElement; node; node = node.parentElement) {
        if (couldBeScrollableY(node)) {
            return node;
        }
    }
    return null;
}

export function useInfiniteScroll({ batchSize, getKey, fetch, onBatch, isEnabled = () => true }) {
    const listEndRef = signal.ref();
    const state = proxy({ isLoading: false, failedKey: null, doneByKey: {} });
    const cursor = { offsetByKey: {}, totalByKey: {} };

    let currentBatch = null;

    function _hasMore(key) {
        if (!isEnabled() || state.doneByKey[key]) {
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
            const { records, total, done } = await fetch({ key, offset, limit: batchSize });
            if (currentBatch !== batch) {
                return null;
            }
            await onBatch?.(records);
            if (currentBatch === batch) {
                cursor.offsetByKey[key] = offset + records.length;
                if (total !== undefined) {
                    cursor.totalByKey[key] = total;
                }
                if (done ?? records.length < batchSize) {
                    state.doneByKey[key] = true;
                }
            }
            return records;
        } catch (error) {
            if (currentBatch !== batch) {
                return null;
            }
            state.failedKey = key;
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
            currentBatch = null;
            state.isLoading = false;
        }
        state.failedKey = null;
        if (clearOffsets) {
            cursor.offsetByKey = {};
            cursor.totalByKey = {};
            state.doneByKey = {};
        }
    }

    useEffect(() => {
        const el = listEndRef();
        if (!el || state.isLoading || !canLoadMore()) {
            return;
        }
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
