export function useAsyncLockedMethod(method) {
    let called = false;
    return async (...args) => {
        if (called) {
            return;
        }
        try {
            called = true;
            return await method(...args);
        } finally {
            called = false;
        }
    };
}
