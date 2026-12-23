import { usePlugin, useScope } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const base64Decode = (base64) => {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder("utf-8").decode(bytes);
}


export const printerFetch = (address, path, report, extraParams = {}) => {
    const host = new URL(`http://${address}`).hostname;
    const isIp = /^\d{1,3}(\.\d{1,3}){3}$/.test(host);
    const protocol = isIp || host === "localhost" ? "http" : "https";
    return fetch(`${protocol}://${address}${path}`, {
        method: "POST",
        body: report,
        signal: AbortSignal.timeout(15000),
        targetAddressSpace: isIp ? "local" : undefined,
        ...extraParams,
    });
};


/**
 * Zebra printers host a web server that accepts print jobs
 * This server has not been updated to handle CORS preflight requests,
 * so we have to use "no-cors" mode and can't check the response status.
 */
async function zplPrint(ip, report) {
    try {
        await printerFetch(ip, "/pstprnt", report, {
            headers: {
                "Content-Length": report.length,
                "Content-Type": "text/plain; charset=utf-8",
            },
            mode: "no-cors",
        });
        return { result: true };
    } catch {
        return { result: false };
    }
}

async function ePosPrint(ip, report) {
    try {
        const res = await printerFetch(ip, "/cgi-bin/epos/service.cgi?devid=local_printer", report);
        const body = await res.text();
        const parser = new DOMParser();
        const parsedBody = parser.parseFromString(body, "application/xml");
        const response = parsedBody.querySelector("response");
        return {
            result: response.getAttribute("success") === "true",
            errorCode: response.getAttribute("code"),
        };
    } catch {
        return {
            result: false,
            errorCode: "",
        };
    }
}

export async function printJobs(printer, jobs) {
    const notification = usePlugin(NotificationPlugin);

    jobs = [...jobs]; // copy to allow using the same array for multiple printers
    // print jobs one by one and retry if the printers is waiting for the user to eject the paper
    while (jobs.length > 0) {
        const job = jobs.at(-1);
        if (job.type !== printer.type) {
            jobs.pop();
            continue;
        }
        const print = job.type === "epos" ? ePosPrint : zplPrint;
        const res = await print(printer.ip_address, base64Decode(job.report));

        if (res.result) {
            jobs.pop();
            continue;
        }

        if (res.errorCode === "ERROR_WAIT_EJECT") {
            await new Promise(r => setTimeout(r, 1000));
            continue;
        }

        notification.add(_t(
                "Error occurred while printing the document. Please check the printer and try again: %s",
                res.errorCode
            ), {
                type: "danger",
            },
        );
        jobs.pop();
    }
}

const printerTypeRegistry = registry.category("printer.type.handlers");
printerTypeRegistry.add("epos", (printer, _duplex, jobs) => printJobs(printer, jobs));
printerTypeRegistry.add("zpl", (printer, _duplex, jobs) => printJobs(printer, jobs));

async function printActionHandler(action, options) {
    const scope = useScope();

    const printersCache = useService("report_printers_cache");
    const { report_id, jobs } = action.context;
    if (!jobs?.length) {
        return false;
    }

    const printerSettings = await printersCache.getPrinterSettingsForReport(report_id);
    if (!printerSettings?.selectedPrinters) {
        // If the user does not select any printer, fall back to normal printing
        return false;
    }

    for (const printer of printerSettings.selectedPrinters) {
        const handler = printerTypeRegistry.get(printer.type);
        if (handler) {
            await scope.run(handler, printer, printerSettings.duplex, jobs);
        }
    }
    options.onClose?.();
    return true;
}

registry
    .category("ir.actions.report handlers")
    .add("print_action_handler", printActionHandler);
