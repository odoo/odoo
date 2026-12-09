import { Component, t, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { WebRtcDebugPopup } from "@point_of_sale/app/webrtc/debug/webrtc_debug_popup";

/**
 * Button opening the WebRTC debug popup, shown with the `debug_webrtc=1` URL param.
 */
export class WebRtcDebugWidget extends Component {
    static template = "point_of_sale.WebRtcDebugWidget";
    props = useProps({ besideDebugWidget: t.boolean().optional(false) });

    setup() {
        this.dialog = useService("dialog");
    }

    open() {
        this.dialog.add(WebRtcDebugPopup);
    }
}
