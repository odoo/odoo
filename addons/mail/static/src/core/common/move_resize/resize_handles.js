import { RESIZE_CURSORS } from "@mail/core/common/move_resize/move_resize";

import { Component, t, useProps } from "@odoo/owl";

/** @typedef {import("@mail/core/common/move_resize/move_resize").ResizeEdges} ResizeEdges */

/**
 * Handles on the edges and corners of the closest positioned ancestor, partly outside of it:
 * that ancestor must not clip them.
 */
export class ResizeHandles extends Component {
    static template = "mail.ResizeHandles";

    cursors = RESIZE_CURSORS;

    setup() {
        this.props = useProps({
            /** @type {ResizeEdges[]} */
            edges: t.array(t.string()),
            onResizeStart: t.function([t.any(), t.string()]),
        });
    }
}
