import { Plugin } from "@html_editor/plugin";

export class MentionClickPlugin extends Plugin {
    static id = "mentionClick";

    setup() {
        this.addDomListener(this.editable, "click", this.onClick, true);
    }

    /** @param {MouseEvent} ev */
    onClick(ev) {
        // ctrl/cmd+click opens the mention in a new tab, as for any link of the draft
        if (
            !ev.ctrlKey &&
            !ev.metaKey &&
            this.config.composerPluginDependencies.onClickMention(ev)
        ) {
            ev.stopPropagation();
        }
    }
}
