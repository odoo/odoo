import { Component, onWillDestroy, onWillStart, proxy, signal, useProps, t } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useAutofocus, useBus, useService } from "@web/core/utils/hooks";
import { showPreview } from "@website/utils/misc";

const { DateTime } = luxon;
const DRAFT = "draft";

export class VersionHistoryPanel extends Component {
    static template = "website.VersionHistoryPanel";
    props = useProps({ scope: t.selection(["page", "website"]), close: t.function() });

    setup() {
        this.website = useService("website");
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.ui = useService("ui");
        this.DRAFT = DRAFT;
        this.state = proxy({
            versions: [],
            draftChanges: [],
            limit: 0,
            selected: null,
            renamedId: null,
            pageKey: this.website.currentWebsite.metadata.viewXmlid,
        });
        useBus(registry.category("website_systray"), "CONTENT-UPDATED", () => {
            this.state.pageKey = this.website.currentWebsite.metadata.viewXmlid;
        });
        this.nameRef = useAutofocus({ ref: signal.ref() });
        // A past version is only shown while its history is open.
        onWillDestroy(() => {
            const { selected } = this.state;
            const { contentWindow } = this.website;
            if (contentWindow && selected && selected !== DRAFT && selected !== this.liveId) {
                showPreview(contentWindow);
            }
        });
        onWillStart(async () => {
            const history = await this.orm.call("website.version", "get_history", [
                this.website.currentWebsiteId,
            ]);
            this.state.versions = history.versions.map((version) => ({
                ...version,
                date: deserializeDateTime(version.date),
            }));
            this.state.draftChanges = history.draft_changes;
            this.state.limit = history.limit;
            this.state.selected =
                this.website.previewVersion ||
                (this.website.isDraftPreview && this.hasDraft ? DRAFT : this.liveId);
        });
    }

    get isPageHistory() {
        return this.props.scope === "page";
    }

    get hasDraft() {
        return this.isPageHistory
            ? this.state.draftChanges.some((change) => change.key === this.state.pageKey)
            : this.state.draftChanges.length > 0;
    }

    /**
     * The history of a page only has the versions that changed its own
     * content, and the original one, which changed nothing.
     */
    get versions() {
        if (!this.isPageHistory) {
            return this.state.versions;
        }
        return this.state.versions.filter(
            ({ changes }) =>
                !changes.length || changes.some((change) => change.key === this.state.pageKey)
        );
    }

    /** The last version is the one the visitors see. */
    get liveId() {
        return this.versions[0]?.id;
    }

    get days() {
        const days = [];
        for (const version of this.versions) {
            const label = this.formatDay(version.date);
            if (days.at(-1)?.label !== label) {
                days.push({ label, versions: [] });
            }
            days.at(-1).versions.push(version);
        }
        return days;
    }

    get limitText() {
        return _t("The last %(limit)s versions are kept.", { limit: this.state.limit });
    }

    formatDay(date) {
        const today = DateTime.local().startOf("day");
        const days = today.diff(date.startOf("day"), "days").days;
        if (days < 1) {
            return _t("Today");
        }
        return days < 2 ? _t("Yesterday") : date.toLocaleString(DateTime.DATE_FULL);
    }

    formatTime(date) {
        return date.toLocaleString(DateTime.TIME_SIMPLE);
    }

    formatDateTime(date) {
        return formatDateTime(date);
    }

    /**
     * @param {number|"draft"} selected
     * @param {string} [href] the page to show, the current one by default
     */
    select(selected, href) {
        if (!href && selected === this.state.selected) {
            return;
        }
        href ||= this.website.contentWindow.location.href;
        this.state.selected = selected;
        this.state.renamedId = null;
        const contentWindow = this.website.contentWindow;
        this.ui.block();
        contentWindow.frameElement.addEventListener("load", () => this.ui.unblock(), {
            once: true,
        });
        showPreview(contentWindow, {
            href,
            draft: selected === DRAFT,
            version: selected !== DRAFT && selected !== this.liveId && selected,
        });
    }

    async rename(version, name) {
        this.state.renamedId = null;
        name = name.trim();
        if (name !== (version.name || "")) {
            await this.orm.write("website.version", [version.id], { name });
            version.name = name;
        }
    }

    onNameKeydown(ev, version) {
        if (ev.key === "Enter") {
            ev.target.blur();
        } else if (ev.key === "Escape") {
            ev.stopPropagation();
            ev.target.value = version.name || "";
            ev.target.blur();
        }
    }

    restore(version) {
        const date = this.formatDateTime(version.date);
        this.dialog.add(ConfirmationDialog, {
            title: _t("Restore this version?"),
            body: (this.isPageHistory
                ? [
                      _t(
                          "This page will be restored in your draft as it was in the version of %(date)s. The rest of your draft is kept.",
                          { date }
                      ),
                      _t("Your visitors keep seeing the live website until you publish the draft."),
                      _t(
                          "Only the design of the page is restored. The header, the footer, the theme, the menu and the content of your records are not changed."
                      ),
                  ]
                : [
                      this.state.draftChanges.length
                          ? _t("Your draft will be replaced by the version of %(date)s.", { date })
                          : _t("The version of %(date)s will be restored as your draft.", { date }),
                      _t("Your visitors keep seeing the live website until you publish the draft."),
                      _t(
                          "Only the design is restored: the pages, the theme and the menu. The content of your records is not changed."
                      ),
                  ]
            ).join(" "),
            confirmLabel: _t("Restore as draft"),
            cancelLabel: _t("Cancel"),
            confirm: async () => {
                await this.orm.call("website.version", "restore", [[version.id]], {
                    view_key: this.isPageHistory ? this.state.pageKey : undefined,
                });
                this.select(DRAFT);
                this.props.close();
            },
            cancel: () => {},
        });
    }

    discardDraft() {
        this.dialog.add(ConfirmationDialog, {
            title: this.isPageHistory
                ? _t("Discard the draft of this page?")
                : _t("Discard your draft?"),
            body: this.isPageHistory
                ? _t("The unpublished changes of this page will be lost. This cannot be undone.")
                : _t(
                      "All the unpublished changes of your website will be lost. This cannot be undone."
                  ),
            confirmLabel: _t("Discard draft"),
            confirmClass: "btn-danger",
            cancelLabel: _t("Cancel"),
            confirm: async () => {
                await this.orm.call("website", "delete_draft", [[this.website.currentWebsiteId]], {
                    view_key: this.isPageHistory ? this.state.pageKey : undefined,
                });
                this.select(this.liveId, this.website.contentWindow.location.href);
                this.props.close();
            },
            cancel: () => {},
        });
    }
}
