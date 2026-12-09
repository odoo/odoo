import { Plugin } from "@html_editor/plugin";

import { MENTION_SELECTOR } from "@mail/core/common/plugin/mention_plugin";

export class MentionClickPlugin extends Plugin {
    static id = "mentionClick";

    setup() {
        this.addDomListener(this.editable, "mousedown", this.onMousedown);
        this.addDomListener(this.editable, "click", this.onClick, true);
    }

    /** @param {MouseEvent} ev */
    onMousedown(ev) {
        if (ev.target.closest(MENTION_SELECTOR)) {
            ev.preventDefault();
        }
    }

    /** @param {MouseEvent} ev */
    onClick(ev) {
        if (this.config.composerPluginDependencies.previewMention(ev)) {
            ev.stopPropagation();
        }
    }
}
