import { CalendarEventQuickCreateFormViewDialog } from "@calendar/views/calendar_form/calendar_event_quick_create";
import { findDatetimes } from "@calendar/core/web/message_datetime/message_datetime_parser";
import { Message } from "@mail/core/common/message";
import { isBlock } from "@html_editor/utils/blocks";

import { formatDateTime, serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";

/** Text never read as a date: links (mentions included), code, quoted history... */
const EXCLUDED_SELECTOR =
    "a, button, blockquote, code, pre, script, style, [data-embedded], [data-o-mail-quote], " +
    ".o-discuss-readonly-mention, .o-mail-Message-edited";

/** Inline formatting stays in one run; blocks and excluded elements end it. */
function collectTextRuns(node, runs = [[]]) {
    for (const child of node.childNodes) {
        if (child.nodeType === Node.TEXT_NODE) {
            runs.at(-1).push(child);
        } else if (child.matches?.(EXCLUDED_SELECTOR)) {
            runs.push([]);
        } else if (isBlock(child) || child.matches?.("br, tfoot")) {
            runs.push([]);
            collectTextRuns(child, runs);
            runs.push([]);
        } else {
            collectTextRuns(child, runs);
        }
    }
    return runs;
}

/** Read each node's length before splitting it; slots are wrapped from last to first. */
function wrapSlot(textNodes, { index, length }, title, { onClick, onMouseenter }) {
    let start = 0;
    for (const textNode of textNodes) {
        const from = Math.max(index - start, 0);
        const text = textNode.data.slice(from, Math.max(index + length - start, 0));
        start += textNode.length;
        const trimmed = text.trim();
        if (!trimmed) {
            continue;
        }
        const offset = from + text.indexOf(trimmed);
        const buttonEl = document.createElement("button");
        buttonEl.type = "button";
        buttonEl.className = "o_calendar_message_datetime";
        // Inline styles also apply inside email bodies' shadow DOM.
        buttonEl.style.cssText =
            "padding: 0; border: 0; background: none; color: inherit; font: inherit;" +
            "text-decoration: underline; cursor: pointer;";
        buttonEl.title = title;
        textNode.splitText(offset + trimmed.length);
        buttonEl.append(textNode.splitText(offset));
        textNode.after(buttonEl);
        // Only generated buttons open the dialog, not matching classes in message HTML.
        buttonEl.addEventListener("click", (ev) => {
            ev.stopPropagation();
            onClick();
        });
        buttonEl.addEventListener("mouseenter", () => onMouseenter(buttonEl));
    }
}

/** The author's timezone if loaded (e.g. as member or follower), else the reader's. */
function authorZone(message) {
    const tz = message.author_id?.tz;
    return tz && luxon.Info.isValidIANAZone(tz) ? tz : luxon.DateTime.local().zoneName;
}

/** The slot in the author's timezone, fetched unless loaded when the message was rendered. */
async function authorSlot(message, { start, stop, allDay }) {
    if (!allDay && message.author_id && message.author_id.tz === undefined && user.isInternalUser) {
        await message.store["res.partner"].getOrFetch(message.author_id.id, ["tz"]);
    }
    const toAuthorZone = (date) => date?.setZone(authorZone(message), { keepLocalTime: true });
    return { start: toAuthorZone(start), stop: toAuthorZone(stop), allDay };
}

function slotTitle({ start, allDay }) {
    // Compare offsets at the meeting time to handle timezone aliases i.e., Asia/Kolkata vs Asia/Calcutta.
    return !allDay && start.offset !== start.toLocal().offset
        ? _t("Schedule a meeting: %(datetime)s in your timezone (%(timezone)s)", {
              datetime: formatDateTime(start),
              timezone: luxon.DateTime.local().zoneName,
          })
        : _t("Schedule a meeting");
}

function wrapDatetimes(bodyEl, env, message) {
    if (!bodyEl || !message.thread || !["comment", "email"].includes(message.message_type)) {
        return;
    }
    const now = luxon.DateTime.now();
    const timezone = authorZone(message);
    const today = now.setZone(timezone).startOf("day");
    const options = {
        anchor: (message.editedDate ?? message.date ?? now).setZone(timezone),
        locales: [user.lang, "en"].filter(Boolean),
        dateFormat: localization.dateFormat,
    };
    for (const textNodes of collectTextRuns(bodyEl)) {
        const text = textNodes.map((node) => node.data).join("");
        const slots = findDatetimes(text, options).filter(
            // a range is upcoming until its end
            ({ start, stop, allDay }) => (stop ?? start) >= (allDay ? today : now)
        );
        for (const slot of slots.reverse()) {
            // the author's timezone is fetched on the first hover, so the tooltip and dialog use it
            let zonedSlot;
            const getZonedSlot = () => (zonedSlot ??= authorSlot(message, slot));
            wrapSlot(textNodes, slot, slotTitle(slot), {
                onClick: async () => openEventDialog(env, message, await getZonedSlot()),
                onMouseenter: async (el) => (el.title = slotTitle(await getZonedSlot())),
            });
        }
    }
}

async function openEventDialog(env, message, { start, stop, allDay }) {
    if (!stop && !allDay) {
        // the server defaults the stop on now, not on the start
        const hours = await env.services.orm.call("calendar.event", "get_default_duration");
        stop = start.plus({ minutes: Math.round(hours * 60) });
    }
    // a day written without a time is an all day event, with dates as in the calendar
    const serialize = allDay ? serializeDate : serializeDateTime;
    const thread = message.thread;
    const isRecord = thread.model !== "discuss.channel";
    // checks the recipients of a posted message, not those of an incoming email
    const recipients = message.message_type === "comment" ? message.partner_ids : [];
    const partnerIds = [user.partnerId, message.author_id?.id, ...recipients.map(({ id }) => id)];
    env.services.dialog.add(CalendarEventQuickCreateFormViewDialog, {
        resModel: "calendar.event",
        title: _t("New Event"),
        size: "md",
        context: {
            form_view_ref: "calendar.view_calendar_event_form_quick_create",
            default_name: thread.displayName,
            default_allday: allDay,
            default_start: serialize(start),
            default_stop: serialize(stop ?? start),
            default_partner_ids: [...new Set(partnerIds.filter(Boolean))],
            ...(isRecord && { default_res_model: thread.model, default_res_id: thread.id }),
        },
        // shows the meeting activity the event created on the record
        onRecordSaved: () => isRecord && thread.fetchThreadData(["activities"]),
    });
}

patch(Message.prototype, {
    prepareMessageBody(bodyEl) {
        const roots = super.prepareMessageBody(...arguments);
        wrapDatetimes(bodyEl, this.env, this.message);
        return roots;
    },
});
