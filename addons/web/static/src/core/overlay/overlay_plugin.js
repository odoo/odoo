import {
    applyDefaults,
    assertType,
    Component,
    computed,
    Plugin,
    Resource,
    signal,
    t,
    untrack,
    usePlugin,
} from "@odoo/owl";
import { registry } from "../registry";
import { services } from "@web/core/services";

const DEFAULT_SEQUENCE = 50;

const OverlayOptionsSchema = t.object({
    scope: t.object().optional(),
    onRemove: t.function().optional(),
    sequence: t.number().optional(DEFAULT_SEQUENCE),
    rootId: t.string().optional(),
});

const OverlayItemSchema = t.object({
    id: t.number(),
    component: t.constructor(Component),
    scope: t.object().optional(),
    props: t.object(),
    rootId: t.string().optional(),
    sequence: t.number(),
    zIndex: t.function(),
    remove: t.function(),
});

const LayerOptionsSchema = t.object({
    rootId: t.string().optional(),
});

/**
 * Place of an element rendered outside of the overlay container, such as a
 * floating chat window, in the stacking order of the overlays.
 *
 * @typedef OverlayLayer
 * @property {() => string | undefined} zIndex z-index of the element while it
 *  is raised, `undefined` while it is below every overlay
 * @property {() => void} raise puts the element above the overlays currently
 *  open, overlays added afterwards go above it. The element returns below every
 *  overlay once all of these are closed. Overlays with a higher sequence than
 *  the default one always stay above it.
 * @property {() => void} remove
 */

/**
 * @param {number} [offset]
 * @returns {string | undefined}
 */
function toZIndex(offset) {
    return offset ? `calc(var(--o-bs-zindex-modal) + ${offset})` : undefined;
}

export class OverlayPlugin extends Plugin {
    #nextId = 0;
    #nextRaise = 0;
    #overlays = new Resource({
        name: "overlays",
        validation: OverlayItemSchema,
    });
    #layers = new Resource({ name: "overlay layers" });
    overlays = computed(() => this.#overlays.items());
    /**
     * Offset from the base z-index of the overlays, for each overlay above a
     * raised layer and each raised layer: a raised layer sits one step above
     * the overlays below it, and the overlays above it one step higher.
     */
    #offsets = computed(() => {
        const offsets = new Map();
        const layers = this.#layers.items().filter((layer) => layer.raised());
        for (const rootId of new Set(layers.map((layer) => layer.rootId))) {
            const overlays = this.overlays().filter((overlay) => overlay.rootId === rootId);
            const layersAfter = overlays.map(() => []);
            for (const layer of layers.filter((layer) => layer.rootId === rootId)) {
                const index = overlays.findLastIndex(
                    (overlay) =>
                        overlay.sequence <= DEFAULT_SEQUENCE && overlay.id <= layer.raised().above
                );
                layersAfter[index]?.push(layer);
            }
            let offset = 0;
            for (const [index, overlay] of overlays.entries()) {
                if (offset) {
                    offsets.set(overlay, offset);
                }
                const raisedLayers = layersAfter[index].sort(
                    (layer1, layer2) => layer1.raised().order - layer2.raised().order
                );
                for (const layer of raisedLayers) {
                    offsets.set(layer, offset + 1);
                    offset += 2;
                }
            }
        }
        return offsets;
    });

    /**
     * @param {typeof Component} component
     * @param {object} props
     * @param {OverlayOptionsSchema} [options]
     * @returns {() => Promise<void>}
     */
    add(component, props, options = {}) {
        return untrack(() => {
            assertType(options, OverlayOptionsSchema);
            options = applyDefaults(options, OverlayOptionsSchema);

            const overlay = {
                id: ++this.#nextId,
                component,
                scope: options.scope,
                props,
                rootId: options.rootId,
                sequence: options.sequence,
                zIndex: computed(() => toZIndex(this.#offsets().get(overlay))),
                remove: async (removeParams) => {
                    if (this.#overlays.has(overlay)) {
                        await options.onRemove?.(removeParams);
                        this.#overlays.delete(overlay);
                    }
                },
            };
            this.#overlays.add(overlay, { sequence: options.sequence });
            return overlay.remove;
        });
    }

    /**
     * @param {LayerOptionsSchema} [options]
     * @returns {OverlayLayer}
     */
    addLayer(options = {}) {
        assertType(options, LayerOptionsSchema);
        const layer = {
            rootId: options.rootId,
            /** @type {import("@odoo/owl").Signal<{ above: number, order: number } | null>} */
            raised: signal(null),
        };
        this.#layers.add(layer);
        return {
            zIndex: computed(() => toZIndex(this.#offsets().get(layer))),
            raise: () =>
                untrack(() => {
                    const below = this.overlays().filter(
                        (overlay) =>
                            overlay.rootId === layer.rootId && overlay.sequence <= DEFAULT_SEQUENCE
                    );
                    layer.raised.set(
                        below.length
                            ? {
                                  above: Math.max(...below.map((overlay) => overlay.id)),
                                  order: ++this.#nextRaise,
                              }
                            : null
                    );
                }),
            remove: () => this.#layers.delete(layer),
        };
    }
}

services.add(OverlayPlugin);

/**
 * -----------------------------------------------------------------------------
 * @todo owl3 migration
 * temporary - to remove when all use of the overlay service are removed
 * -----------------------------------------------------------------------------
 */
export const overlayService = {
    start() {
        return usePlugin(OverlayPlugin);
    },
};

registry.category("services").add("overlay", overlayService);
