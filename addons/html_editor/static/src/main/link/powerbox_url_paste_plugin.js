import { Plugin } from "@html_editor/plugin";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_service";

/**
 * @typedef {import("@html_editor/core/user_command_plugin").UserCommand} UserCommand
 *
 * @typedef {((url: string) => UserCommand)[]} paste_media_url_command_providers
 */

export class MediaUrlPastePlugin extends Plugin {
    static id = "mediaUrlPaste";
    static dependencies = ["link", "dom", "history", "powerbox"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        paste_url_overrides: this.openPowerboxOnUrlPaste.bind(this),
    };

    setup() {
        this.addDomListener(this.editable, "keydown", (ev) => {
            this.isCtrlShiftV = getActiveHotkey(ev) === "control+shift+v";
        });
        this.addDomListener(this.editable, "keyup", () => {
            delete this.isCtrlShiftV;
        });
    }

    /**
     * @param {string} text
     * @param {string} url
     */
    openPowerboxOnUrlPaste(text, url) {
        if (this.isCtrlShiftV) {
            // Paste the URL as link on Ctrl+Shift+V.
            return;
        }
        const commands = this.getResource("paste_media_url_command_providers")
            .map((provider) => provider(url))
            .filter(Boolean);
        if (commands.length) {
            commands.push(this.dependencies.link.getPathAsUrlCommand(text, url));
            const restoreSavepoint = this.dependencies.history.makeSavePoint();
            // Open powerbox with commands to embed media or paste as link.
            // Insert URL as text, revert it later if a command is triggered.
            this.dependencies.dom.insert(text);
            this.dependencies.history.addStep();
            this.dependencies.powerbox.openPowerbox({ commands, onApplyCommand: restoreSavepoint });
            return true;
        }
    }
}
