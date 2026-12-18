import { Plugin } from "@html_editor/plugin";

export class MentionClickPlugin extends Plugin {
    static id = "mentionClick";

    setup() {
        this.addDomListener(this.editable, "click", this.onClick, true);
    }

    /** @param {MouseEvent} ev */
    onClick(ev) {
        if (this.services["mail.store"].handleClickOnMention(ev)) {
            ev.stopPropagation();
        }
    }
}
