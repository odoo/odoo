/**
 * Usage: node swc_minify.js <path of @swc/core>
 * stdin: JSON list of sources
 * stdout: JSON list of minified sources, null for the rejected ones
 */
const { readFileSync } = require("fs");
const { minify } = require(process.argv[2]);

const ANONYMOUS_CLASS = /(?<![\w$])([\w$]+)\s*=\s*class\s*(?:\{|extends\b)/g;

// Class names are kept because some code reads them at runtime.
function minifySource(source) {
    const reserved = Array.from(source.matchAll(ANONYMOUS_CLASS), (match) => match[1]);
    const inline = !reserved.length;
    return minify(source, {
        compress: { keep_classnames: true, collapse_vars: inline, inline, reduce_vars: inline },
        mangle: { keep_classnames: true, reserved },
        module: false,
    });
}

Promise.allSettled(JSON.parse(readFileSync(0, "utf8")).map(minifySource)).then((results) =>
    process.stdout.write(JSON.stringify(results.map(({ value }) => value?.code)))
);
