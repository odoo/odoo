import { Registry, t } from "@odoo/owl";

/**
 * @typedef {import("./command_palette").CommandPaletteConfig} CommandPaletteConfig
 * @typedef {import("../hotkeys/hotkey_plugin").HotkeyOptions} HotkeyOptions
 */

/**
 * @typedef {{
 *  name: TranslatedString;
 *  action: ()=>(void | CommandPaletteConfig);
 *  href?: string;
 *  className?: string;
 * }} Command
 */

/**
 * @typedef {{
 *  category?: string;
 *  isAvailable?: ()=>(boolean);
 *  global?: boolean;
 *  hotkey?: string;
 *  hotkeyOptions?: HotkeyOptions;
 *  identifier?: string;
 *  activeElement?: HTMLElement;
 * }} CommandOptions
 */

/**
 * Commands listed in the command palette, loaded in every bundle. It only holds
 * data: whoever adds a command also binds its hotkey (see useCommand).
 *
 * @type {Registry<Command & CommandOptions>}
 */
export const commandRegistry = new Registry({
    name: "commands",
    validation: t.object({
        name: t.customValidator(t.string(), (name) => name.length > 0),
        action: t.function(),
    }),
});
