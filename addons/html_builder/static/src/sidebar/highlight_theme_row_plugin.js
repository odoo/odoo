import { Plugin, signal, t, useConfig } from "@odoo/owl";

export class HighlightThemeRowPlugin extends Plugin {
    openThemeTab = useConfig("openThemeTab", t.function().optional());

    colorPresetToShow = signal(null);
    targetRowId = signal(null);

    openThemeOption(reveal) {
        this.setThemeReveal(reveal);
        this.openThemeTab();
    }

    setThemeReveal({ presetId = null, targetRowId = null } = {}) {
        this.colorPresetToShow.set(presetId);
        this.targetRowId.set(targetRowId);
    }
}
