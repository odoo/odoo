import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { CommandPalette } from "./command_palette";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { GlobalBusPlugin } from "@web/core/global_bus_plugin";
import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";

import {
    Component,
    EventBus,
    onWillDestroy,
    Plugin,
    signal,
    t,
    useListener,
    usePlugin,
    useProps,
} from "@odoo/owl";

/**
 * @typedef {import("./command_palette").CommandPaletteConfig} CommandPaletteConfig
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

    #isPaletteOpened = signal(false);
    #bus = new EventBus();

    setup() {
        // The hotkeys (this one and the commands' ones) use the private open
        // methods, so that patching the public ones (e.g. knowledge portal) only
        // neutralizes the other callers.
        const removeHotkey = this.#hotkey.add("control+k", this.#openMainPalette.bind(this), {
            bypassEditableProtection: true,
            global: true,
        });
        onWillDestroy(removeHotkey);
        useListener(this.#globalBus, "COMMAND:OPEN-PALETTE", ({ detail }) => {
            if (!this.#isPaletteOpened()) {
                this.#openPalette(detail.config);
            }
        });
        useListener(this.#globalBus, "COMMAND:OPEN-MAIN-PALETTE", ({ detail }) =>
            this.openMainPalette(detail?.config, detail?.onClose)
        );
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
}

services.add(CommandPlugin);
