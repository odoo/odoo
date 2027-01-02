export const helpers = {
    *drop(count) {
        let i = 0;
        for (const value of this) {
            if (i++ >= count) {
                yield value;
            }
        }
    },
    *take(count) {
        if (count <= 0) {
            return;
        }
        let i = 0;
        for (const value of this) {
            yield value;
            if (++i >= count) {
                return;
            }
        }
    },
    toArray() {
        return [...this];
    },
    every(fn) {
        let i = 0;
        for (const value of this) {
            if (!fn(value, i++)) {
                return false;
            }
        }
        return true;
    },
    *filter(fn) {
        let i = 0;
        for (const value of this) {
            if (fn(value, i++)) {
                yield value;
            }
        }
    },
    find(fn) {
        let i = 0;
        for (const value of this) {
            if (fn(value, i++)) {
                return value;
            }
        }
    },
    *flatMap(fn) {
        let i = 0;
        for (const value of this) {
            yield* fn(value, i++);
        }
    },
    forEach(fn) {
        let i = 0;
        for (const value of this) {
            fn(value, i++);
        }
    },
    *map(fn) {
        let i = 0;
        for (const value of this) {
            yield fn(value, i++);
        }
    },
    reduce(fn, ...initial) {
        const values = [...this];
        return values.reduce((acc, value, i) => fn(acc, value, i), ...initial);
    },
    some(fn) {
        let i = 0;
        for (const value of this) {
            if (fn(value, i++)) {
                return true;
            }
        }
        return false;
    },
};

// Safari < 18.4 and Firefox < 131 don't support iterator helpers
const iteratorPrototype = Object.getPrototypeOf(Object.getPrototypeOf([][Symbol.iterator]()));
for (const [name, value] of Object.entries(helpers)) {
    if (!iteratorPrototype[name]) {
        Object.defineProperty(iteratorPrototype, name, {
            configurable: true,
            writable: true,
            value,
        });
    }
}
