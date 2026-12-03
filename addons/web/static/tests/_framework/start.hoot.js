// ! WARNING: this module cannot depend on modules not ending with ".hoot" (except libs) !

import { definePreset, defineTags, globals, isHootReady } from "@odoo/hoot";
import { runTests } from "./module_set.hoot";

/**
 * Faces of the "Roboto" font family, used by the backend when installed on the
 * system. Registering any face of a family hides the system faces of that
 * family, so every face is registered to keep text measurements consistent.
 *
 * @type {[name: string, weight: string, style: string][]}
 */
const ROBOTO_FACES = [
    ["Black", "900", "normal"],
    ["BlackItalic", "900", "italic"],
    ["Bold", "700", "normal"],
    ["BoldItalic", "700", "italic"],
    ["Italic", "400", "italic"],
    ["Light", "300", "normal"],
    ["LightItalic", "300", "italic"],
    ["Medium", "500", "normal"],
    ["MediumItalic", "500", "italic"],
    ["Regular", "400", "normal"],
    ["Thin", "100", "normal"],
    ["ThinItalic", "100", "italic"],
];
const ROBOTO_URL = "/web/static/fonts/google/Roboto";

function beforeFocusRequired(test) {
    if (!document.hasFocus()) {
        console.warn(
            "[FOCUS REQUIRED]",
            `test "${test.name}" requires focus inside of the browser window and will probably fail without it`
        );
    }
}

function loadRobotoFaces() {
    return Promise.all(
        ROBOTO_FACES.map(async ([name, weight, style]) => {
            const url = `url(${ROBOTO_URL}/Roboto-${name}.ttf)`;
            const face = new FontFace("Roboto", url, { style, weight });
            document.fonts.add(await face.load());
        })
    );
}

definePreset("desktop", {
    icon: "fa-desktop",
    label: "Desktop",
    size: [1366, 768],
    tags: ["-mobile"],
    touch: false,
});
definePreset("mobile", {
    icon: "fa-mobile font-bold",
    label: "Mobile",
    size: [375, 667],
    tags: ["-desktop"],
    touch: true,
});
defineTags(
    {
        name: "desktop",
        exclude: ["headless", "mobile"],
    },
    {
        name: "mobile",
        exclude: ["desktop", "headless"],
    },
    {
        name: "headless",
        exclude: ["desktop", "mobile"],
    },
    {
        name: "focus required",
        before: beforeFocusRequired,
    }
);

// Invoke tests after the interface has finished loading.
Promise.all([isHootReady, loadRobotoFaces()])
    .then(() => runTests({ fileSuffix: ".test" }))
    .catch((error) => {
        // Bypass the logger, as the server does not stop on a "[HOOT]" error.
        globals.console.error("Test run aborted:", error);
    });
