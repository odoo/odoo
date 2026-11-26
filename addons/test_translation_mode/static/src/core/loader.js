/**
 * This file is loaded on every page. The rest of translate mode is only loaded in translate mode,
 * from the bundle test_translation_mode.assets.
 */
import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { installCanvasCapture } from "../scan/canvas_texts";
import { startCollectingServerStrings } from "../scan/unmarked_texts";
import { isTranslateMode, translateMode } from "./mode";

export const translateModeLoaderService = {
    async start(env) {
        translateMode.active = isTranslateMode(env.debug);
        // In an iframe (the website preview, the editor), the panel of the page around it already
        // shows the terms of the iframe.
        if (!translateMode.active || window !== window.top) {
            return;
        }
        // These start right away, or the first charts and server strings are missed.
        installCanvasCapture();
        startCollectingServerStrings();
        // In the unit tests, the bundle is already loaded (it is in web.assets_unit_tests).
        if (!registry.category("services").contains("translate_mode")) {
            // The first screen waits for it, so that its patches apply to it.
            await loadBundle("test_translation_mode.assets");
        }
    },
};

registry.category("services").add("translate_mode_loader", translateModeLoaderService);
