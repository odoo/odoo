import { Component, signal, useProps } from "@odoo/owl";
import { printerFetch } from "@printer/print_action_handler";
import { formatDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

const { DateTime } = luxon;

const EPSON_ERRORS = {
    DeviceNotFound: _t(
        "Check the printer configuration for the 'Device ID' setting.\nIt should be set to: 'local_printer'"
    ),
    EPTR_AUTOMATICAL: _t(
        "Continuous printing of high-density printing caused a printing error. Please retry later"
    ),
    EPTR_COVER_OPEN: _t("Printer cover is open, please close it before printing"),
    EPTR_CUTTER: _t("The cutter has a foreign matter, please check the cutter mechanism"),
    EPTR_MECHANICAL: _t("Mechanical error, please check the printer"),
    EPTR_REC_EMPTY: _t("The paper is empty, please load paper into the printer"),
    EPTR_UNRECOVERABLE: _t("Low voltage unrecoverable error occurred, please check the printer"),
    EX_BADPORT: _t("The device is not connected, please check the printer power / connection"),
    EX_TIMEOUT: _t("Timeout occurred, please try again"),
    ERROR_WAIT_EJECT: _t(
        "An already printed page is waiting to be taken out. Remove it, then try again."
    ),
};

export class PrinterTestButton extends Component {
    static template = "printer.PrinterTestButton";
    props = useProps(standardWidgetProps);

    setup() {
        this.notification = useService("notification");
        this.running = signal(false);
    }

    async onClick() {
        const printer = this.props.record.data;
        this.running.set(true);
        try {
            if (printer.type === "zpl") {
                await this.testZplPrinter(printer);
            } else {
                await this.testEposPrinter(printer);
            }
        } finally {
            this.running.set(false);
        }
    }

    getZplLabel(printer) {
        return (
            "^XA^CI28" +
            `^FO10,8^A0N,26,22^FD${_t("Test label")}^FS` +
            `^FO10,38^A0N,26,22^FD${printer.ip_address}^FS` +
            `^FO10,68^A0N,26,22^FD${formatDate(DateTime.now())}^FS` +
            "^XZ"
        );
    }

    getEposReceipt(printer) {
        return `
            <s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">
                <s:Body>
                    <epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">
                        <feed line="1" />
                        <text align="center">${_t("Test receipt")}&#10;</text>
                        <text align="center">${printer.ip_address}&#10;</text>
                        <text align="center">${formatDate(DateTime.now())}&#10;</text>
                        <cut type="feed" />
                    </epos-print>
                </s:Body>
            </s:Envelope>`;
    }

    async testZplPrinter(printer) {
        try {
            await printerFetch(printer.ip_address, "/pstprnt", this.getZplLabel(printer), {
                headers: { "Content-Type": "text/plain; charset=utf-8" },
                mode: "no-cors",
            });
            this.notification.add(
                _t(
                    "Test label sent to %(printer)s. If nothing is printed, check the IP address and that this device is on the printer's network.",
                    { printer: printer.name }
                ),
                { type: "info" }
            );
        } catch {
            await this.notifyUnreachable(printer);
        }
    }

    async testEposPrinter(printer) {
        try {
            const res = await printerFetch(
                printer.ip_address,
                "/cgi-bin/epos/service.cgi?devid=local_printer",
                this.getEposReceipt(printer)
            );
            const response = new DOMParser()
                .parseFromString(await res.text(), "application/xml")
                .querySelector("response");
            if (response.getAttribute("success") === "true") {
                this.notification.add(
                    _t("Test page sent to %(printer)s.", { printer: printer.name }),
                    { type: "success" }
                );
            } else {
                const code = response.getAttribute("code");
                const error =
                    EPSON_ERRORS[code] ||
                    _t("The printer did not print the test page: %(code)s", { code });
                this.notification.add(`${printer.name}: ${error}`, { type: "danger" });
            }
        } catch {
            await this.notifyUnreachable(printer);
        }
    }

    async notifyUnreachable(printer) {
        // Browsers that do not know this permission reject the query.
        const permission = await navigator.permissions
            .query({ name: "local-network-access" })
            .catch(() => null);
        const message =
            permission?.state === "denied"
                ? _t(
                      "Local network access is blocked in this browser. Allow it in the site settings."
                  )
                : _t(
                      "%(printer)s cannot be reached at %(ip)s. Check the printer connection or local network access.",
                      { printer: printer.name, ip: printer.ip_address }
                  );
        this.notification.add(message, { type: "danger" });
    }
}

registry.category("view_widgets").add("printer_test_button", { component: PrinterTestButton });
