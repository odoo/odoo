import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { CommandPalette, DefaultCommandItem } from "./command_palette";
import { commandRegistry } from "./command_registry";
import { HotkeyCommandItem } from "./default_providers";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { GlobalBusPlugin } from "@web/core/global_bus_plugin";
import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";
import { UIPlugin } from "@web/core/ui/ui_plugin";

import {
    Component,
    EventBus,
    onWillDestroy,
    Plugin,
    signal,
    t,
    untrack,
    useImmediateEffect,
    useListener,
    usePlugin,
    useProps,
} from "@odoo/owl";

/**
 * @typedef {import("./command_palette").CommandPaletteConfig} CommandPaletteConfig
 * @typedef {import("./command_registry").Command} Command
 * @typedef {import("./command_registry").CommandOptions} CommandOptions
 */

/**
 * @typedef {Command & CommandOptions & {
 *  removeHotkey?: ()=>void;
 * }} CommandRegistration
 */

const commandCategoryRegistry = registry.category("command_categories");
const commandProviderRegistry = registry.category("command_provider");
const commandSetupRegistry = registry.category("command_setup");

class DefaultFooter extends Component {
    static template = "web.DefaultFooter";
    props = useProps({
        switchNamespace: t.function(),
    });
    setup() {
        this.elements = commandSetupRegistry
            .getEntries()
            .map((el) => ({ namespace: el[0], name: el[1].name }))
            .filter((el) => el.name);
    }

    onClick(namespace) {
        this.props.switchNamespace(namespace);
    }
}

export class CommandPlugin extends Plugin {
    #dialog = usePlugin(DialogPlugin);
    #globalBus = usePlugin(GlobalBusPlugin).bus;
    #hotkey = usePlugin(HotkeyPlugin);
    #ui = usePlugin(UIPlugin);

    /** @type {Map<Command & CommandOptions, CommandRegistration>} */
    #registeredCommands = new Map();
    #isPaletteOpened = signal(false);
    #bus = new EventBus();

    setup() {
        // The hotkeys use the private open methods, so that patching the public
        // ones (e.g. knowledge portal) only neutralizes the other callers.
        const removeHotkey = this.#hotkey.add("control+k", this.#openMainPalette.bind(this), {
            bypassEditableProtection: true,
            global: true,
        });
        onWillDestroy(removeHotkey);
        useListener(this.#globalBus, "COMMAND:OPEN-MAIN-PALETTE", ({ detail }) =>
            this.openMainPalette(detail?.config, detail?.onClose)
        );
        useImmediateEffect(() => {
            const commands = commandRegistry.items();
            untrack(() => this.#syncCommands(commands));
        });
    }

    /**
     * @param {CommandPaletteConfig} config command palette config merged with default config
     * @param {Function} [onClose] called when the command palette is closed
     * @returns the actual command palette config if the command palette is already open
     */
    openMainPalette(config, onClose) {
        return this.#openMainPalette(config, onClose);
    }

    /**
     * @param {CommandPaletteConfig} config
     * @param {Function} [onClose] called when the command palette is closed
     */
    openPalette(config, onClose) {
        return this.#openPalette(config, onClose);
    }

    #openMainPalette(config = {}, onClose) {
        const configByNamespace = {};
        for (const provider of commandProviderRegistry.getAll()) {
            const namespace = provider.namespace || "default";
            if (!configByNamespace[namespace]) {
                configByNamespace[namespace] = {
                    categories: [],
                    categoryNames: {},
                };
            }
        }

        for (const [category, el] of commandCategoryRegistry.getEntries()) {
            const namespace = el.namespace || "default";
            const name = el.name;
            if (namespace in configByNamespace) {
                configByNamespace[namespace].categories.push(category);
                configByNamespace[namespace].categoryNames[category] = name;
            }
        }

        for (const [
            namespace,
            { emptyMessage, debounceDelay, placeholder },
        ] of commandSetupRegistry.getEntries()) {
            if (namespace in configByNamespace) {
                if (emptyMessage) {
                    configByNamespace[namespace].emptyMessage = emptyMessage;
                }
                if (debounceDelay !== undefined) {
                    configByNamespace[namespace].debounceDelay = debounceDelay;
                }
                if (placeholder) {
                    configByNamespace[namespace].placeholder = placeholder;
                }
            }
        }

        config = Object.assign(
            {
                configByNamespace,
                FooterComponent: DefaultFooter,
                providers: commandProviderRegistry.getAll(),
            },
            config
        );
        return this.#openPalette(config, onClose);
    }

    #openPalette(config, onClose) {
        if (this.#isPaletteOpened()) {
            this.#bus.trigger("SET-CONFIG", config);
            return;
        }

        // Open Command Palette dialog
        this.#isPaletteOpened.set(true);
        this.#dialog.add(
            CommandPalette,
            {
                config,
                bus: this.#bus,
            },
            {
                onClose: () => {
                    this.#isPaletteOpened.set(false);
                    if (onClose) {
                        onClose();
                    }
                },
            }
        );
    }

    /**
     * @param {(Command & CommandOptions)[]} commands
     */
    #syncCommands(commands) {
        const current = new Set(commands);
        for (const command of this.#registeredCommands.keys()) {
            if (!current.has(command)) {
                this.#unregisterCommand(command);
            }
        }
        for (const command of commands) {
            if (!this.#registeredCommands.has(command)) {
                this.#registerCommand(command);
            }
        }
    }

    /**
     * @param {Command & CommandOptions} command
     */
    #registerCommand(command) {
        const registration = Object.assign({}, command);
        if (registration.identifier) {
            const commandsArray = Array.from(this.#registeredCommands.values());
            const sameName = commandsArray.find((com) => com.name === registration.name);
            if (sameName) {
                if (registration.identifier !== sameName.identifier) {
                    registration.name += ` (${registration.identifier})`;
                    sameName.name += ` (${sameName.identifier})`;
                }
            } else {
                const sameFullName = commandsArray.find(
                    (com) => com.name === registration.name + `(${registration.identifier})`
                );
                if (sameFullName) {
                    registration.name += ` (${registration.identifier})`;
                }
            }
        }
        if (registration.hotkey) {
            const action = async () => {
                const config = await command.action();
                if (!this.#isPaletteOpened() && config) {
                    this.#openPalette(config);
                }
            };
            registration.removeHotkey = this.#hotkey.add(registration.hotkey, action, {
                ...command.hotkeyOptions,
                global: registration.global,
                isAvailable: (...args) => {
                    let available = true;
                    if (registration.isAvailable) {
                        available = registration.isAvailable(...args);
                    }
                    if (available && command.hotkeyOptions?.isAvailable) {
                        available = command.hotkeyOptions?.isAvailable(...args);
                    }
                    return available;
                },
            });
        }

        this.#registeredCommands.set(command, registration);
        if (!command.activeElement) {
            // Due to the way elements are mounted in the DOM by Owl (bottom-to-top),
            // we need to wait the next micro task tick to set the context activate
            // element of the subscription.
            Promise.resolve().then(() => {
                registration.activeElement = this.#ui.activeElement();
            });
        }
    }

    /**
     * @param {Command & CommandOptions} command
     */
    #unregisterCommand(command) {
        this.#registeredCommands.get(command).removeHotkey?.();
        this.#registeredCommands.delete(command);
    }

    /**
     * @param {HTMLElement} activeElement
     * @returns {Command[]}
     */
    getCommands(activeElement) {
        return [...this.#registeredCommands.values()].filter(
            (command) => command.activeElement === activeElement || command.global
        );
    }
}

services.add(CommandPlugin);

commandProviderRegistry.add(
    "command",
    {
        provide(options) {
            const commands = usePlugin(CommandPlugin)
                .getCommands(options.activeElement)
                .map((cmd) => {
                    cmd.category = commandCategoryRegistry.contains(cmd.category)
                        ? cmd.category
                        : "default";
                    return cmd;
                })
                .filter((command) => command.isAvailable === undefined || command.isAvailable());
            // Filter out same category dupplicate commands
            const uniqueCommands = commands.filter(
                (obj, index) =>
                    index ===
                    commands.findIndex((o) => obj.name === o.name && obj.category === o.category)
            );
            return uniqueCommands.map((command) => ({
                Component: command.hotkey ? HotkeyCommandItem : DefaultCommandItem,
                action: command.action,
                category: command.category,
                name: command.name,
                props: {
                    hotkey: command.hotkey,
                    hotkeyOptions: command.hotkeyOptions,
                },
            }));
        },
    },
    // default_providers.js is imported, so its providers are added before this one
    { sequence: 10 }
);
