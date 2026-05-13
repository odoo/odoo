import { Message } from "@mail/core/common/message";

import { types as t, useProps } from "@odoo/owl";

/**
 * Like the Message component, but with the author's name shown in the color to
 * preview.
 */
export class RoleColorPreviewMessage extends Message {
    roleColorProps = useProps({ hexCode: t.signal(t.string()) });

    /** @override */
    get authorNameStyle() {
        const hexCode = this.roleColorProps.hexCode();
        return hexCode ? `color: ${hexCode};` : "";
    }
}
