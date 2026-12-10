import { Resource, t } from "@odoo/owl";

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
 * Commands of the command palette. Loaded in every bundle, so that anyone can
 * add (and delete) a command, while CommandPlugin, where it is started, makes
 * them available in the palette and through their hotkey.
 *
 * @type {Resource<Command & CommandOptions>}
 */
export const commandRegistry = new Resource({
    name: "commands",
    validation: t.object({
        name: t.customValidator(t.string(), (name) => name.length > 0),
        action: t.function(),
    }),
});
