import { _t } from "@web/core/l10n/translation";
import { Plugin, isValidTargetForDomListener } from "../plugin";
import { leftLeafOnlyNotBlockPath } from "@html_editor/utils/dom_state";
import { omit } from "@web/core/utils/objects";
import { escapeRegExp } from "@web/core/utils/strings";
import { withSequence } from "@html_editor/utils/resource";

/**
 * @typedef {Object} ShortcutCategory
 * @property {string} id
 * @property {TranslatedString} name
 *
 * @typedef {ShortcutCategory[]} shortcut_categories
 */

/**
 * @typedef {Object} Shortcut
 * @property {string} hotkey
 * @property {string} commandId
 * @property {Object} [commandParams]
 * @property {string} [categoryId]
 * @property {boolean} [global]
 * @property {boolean} [bypassEditableProtection=true] when false, the shortcut
 *  is ignored when the focus is in an editable element.
 *
 * @typedef {Shortcut[]} shortcuts
 *
 * Example:
 *
 *     resources = {
 *         // See UserCommand
 *         user_commands: [
 *             { id: "myCommands", run: myCommandFunction },
 *         ],
 *         // See ShortcutCategory
 *         shortcut_categories: withSequence(50, {
 *             id: "myCategory",
 *             name: _t("My Category"),
 *         }),
 *         // See Shortcut
 *         shortcuts: [
 *             { hotkey: "control+shift+q", commandId: "myCommands", categoryId: "myCategory" },
 *         ],
 *     }
 */

/**
 * @typedef {{
 *     literals: string[];
 *     commandId: string;
 *     title?: TranslatedString;
 *     commandParams?: object;
 *     inline?: boolean,
 * }[]} shorthands
 */

export class ShortCutPlugin extends Plugin {
    static id = "shortcut";
    static dependencies = [
        "userCommand",
        "selection",
        "split",
        "dom",
        "history",
        "delete",
        "properties",
    ];

    /** @type {import("plugins").EditorResources} */
    resources = {
        on_input_handlers: this.onInput.bind(this),
        user_commands: [
            {
                id: "replaceSymbol",
                run: ({ symbol }) => this.replaceSymbol(symbol),
            },
        ],
        shortcut_categories: [withSequence(10, { id: "general", name: _t("General") })],
        shorthands: [
            {
                title: _t("Right arrow"),
                literals: ["->"],
                commandId: "replaceSymbol",
                commandParams: { symbol: "\u2192" }, //→
                inline: true,
            },
            {
                title: _t("Left arrow"),
                literals: ["<-"],
                commandId: "replaceSymbol",
                commandParams: { symbol: "\u2190" }, //←
                inline: true,
            },
            {
                title: _t("Heavy right arrow"),
                literals: ["=>"],
                commandId: "replaceSymbol",
                commandParams: { symbol: "\u2B95" }, //⮕
                inline: true,
            },
        ],
    };

    setup() {
        const hotkeyService = this.services.hotkey;
        if (!hotkeyService) {
            throw new Error("ShorcutPlugin needs hotkey service to properly work");
        }

        // We override the command palette shortcut to open a palette with an
        // onClose callback to focus the editor and keep the selection without
        // scrolling. We also pass the editable as the area option for this
        // hotkey override, so it only applies when calling the command palette
        // from the editor.
        this.removeEditorCommandPalette = this.services.hotkey.add(
            "control+k",
            () => {
                this.services.command.openMainPalette({}, () => {
                    this.dependencies.selection.focusEditable();
                });
            },
            {
                bypassEditableProtection: true,
                global: true,
                area: () => this.editable,
            }
        );
        if (document !== this.document) {
            hotkeyService.registerIframe({ contentWindow: this.window });
        }
        for (const shortcut of this.getResource("shortcuts")) {
            const command = this.dependencies.userCommand.getCommand(shortcut.commandId);
            this.addShortcut(
                shortcut.hotkey,
                () => {
                    command.run(shortcut.commandParams);
                },
                {
                    isAvailable: command.isAvailable,
                    global: !!shortcut.global,
                    bypassEditableProtection: shortcut.bypassEditableProtection ?? true,
                }
            );
        }
        this.shorthands = this.getResource("shorthands").map((shorthand) => {
            const pattern = `${shorthand.inline ? "" : "^"}(${shorthand.literals
                .map(escapeRegExp)
                .join("|")})$`;
            return {
                ...omit(shorthand, "literals"),
                pattern: new RegExp(pattern),
            };
        });
    }

    destroy() {
        super.destroy();
        this.removeEditorCommandPalette();
    }

    addShortcut(hotkey, action, { isAvailable, global, bypassEditableProtection }) {
        this._cleanups.push(
            this.services.hotkey.add(hotkey, action, {
                bypassEditableProtection,
                allowRepeat: true,
                isAvailable: (target) => {
                    // Shortcuts bypassing the editable protection are available
                    // when focus is in the editable or the toolbar. The others
                    // are available anywhere outside of an editable element.
                    const isFocusInAvailableArea =
                        !bypassEditableProtection ||
                        this.editable.contains(target) ||
                        !!target?.closest(".o-we-toolbar[data-namespace], .o-we-toolbar-dropdown");
                    return (
                        isFocusInAvailableArea &&
                        (!isAvailable ||
                            isAvailable(this.dependencies.selection.getEditableSelection())) &&
                        (global || isValidTargetForDomListener(target))
                    );
                },
            })
        );
    }

    replaceSymbol(symbol) {
        this.dependencies.dom.insert(symbol + "\u00A0");
        this.dependencies.history.commit();
    }

    onInput(ev) {
        if (ev.data !== " ") {
            return;
        }
        const selection = this.dependencies.selection.getEditableSelection();
        if (!this.dependencies.properties.get(selection.anchorNode, "shorthands", true)) {
            return;
        }
        const leftDOMPath = leftLeafOnlyNotBlockPath(selection.anchorNode);
        let spaceOffset = selection.anchorOffset;
        let lineBreak;
        let lineOffset = 0;
        let leftLeaf = leftDOMPath.next().value;
        let textContent = selection.anchorNode.textContent;
        while (leftLeaf) {
            // Calculate spaceOffset by adding lengths of previous text nodes
            // to correctly find offset position for selection within inline
            // elements. e.g. <p>ab<strong>cd []e</strong></p>
            spaceOffset += leftLeaf.length || 0;
            // Similarly, calculate lineOffset to find the beginning of the line
            // by adding lengths of previous nodes from the moment a line break
            // is found.
            if (lineBreak) {
                lineOffset += leftLeaf.length || 0;
            } else if (leftLeaf.nodeName === "BR") {
                lineBreak = leftLeaf;
            }
            textContent = leftLeaf.textContent + textContent;
            leftLeaf = leftDOMPath.next().value;
        }
        const precedingText = textContent.substring(lineOffset, spaceOffset - 1);
        const matchedShortcut = this.shorthands.find(({ pattern }) =>
            pattern.test(precedingText.trimStart())
        );
        if (matchedShortcut) {
            const command = this.dependencies.userCommand.getCommand(matchedShortcut.commandId);
            if (command && (!command.isAvailable || command.isAvailable(selection))) {
                if (lineBreak && !matchedShortcut.inline) {
                    this.dependencies.split.splitBlockSegments();
                }
                // Set selection to the matched string with space
                let offset =
                    matchedShortcut.pattern.exec(precedingText.trimStart())?.[0].length + 1;
                while (offset > 0) {
                    this.dependencies.selection.modifySelection("extend", "backward", "character");
                    offset--;
                }
                this.dependencies.delete.deleteSelection();
                command.run(matchedShortcut.commandParams);
            }
        }
    }
}
