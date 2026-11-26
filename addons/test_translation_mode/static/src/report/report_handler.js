import { registry } from "@web/core/registry";
import { translateMode } from "../core/mode";
import { TranslateModeReportDialog } from "./report_dialog";

/**
 * In translate mode, PDF reports are shown as HTML in a dialog instead of being downloaded.
 * Their texts can then be located and hovered like the rest of the page
 * (PDF documents are never marked). The view printing the report (e.g. a form) stays as it is.
 */
registry
    .category("ir.actions.report handlers")
    .add("translate_mode", async (action, options, env) => {
        if (!translateMode.active || action.report_type !== "qweb-pdf") {
            return false;
        }
        env.services.dialog.add(TranslateModeReportDialog, { action });
        return true;
    });
