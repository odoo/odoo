import { fields } from "@mail/model/export";
import { Store } from "@mail/core/common/store_plugin";
import { router } from "@web/core/browser/router";

import { patch } from "@web/core/utils/patch";

/**
 * Shareable meeting link currently mirrored in the address bar, or `undefined` when not in the
 * full-screen meeting view. Kept in sync from the share url observer below (which gates on the
 * full-screen state) and read back by the router patch below.
 * @type {string|undefined}
 */
let callShareUrl;

// The web client's router owns the address bar and recomputes it from the action state on every
// (debounced) push, so directly writing the meeting link with `history.replaceState` is
// immediately overwritten. Instead, teach the router to emit the link itself: its own pushes then
// render it and there is nothing left to race. `actionStack` is only present on the navigation
// state, so message/record link generation (which passes a bare `{ model, resId }`) keeps its
// normal url.
patch(router, {
    stateToUrl(state) {
        if (callShareUrl && Array.isArray(state.actionStack)) {
            const { pathname, search } = new URL(callShareUrl);
            return `${pathname}${search}`;
        }
        return super.stateToUrl(state);
    },
});

/** @type {import("models").Store} */
const StorePatch = {
    setup() {
        super.setup(...arguments);
        this.rtc = this.computed(() => this.Rtc.insert({}));
        /**
         * Background images offered by the company for video calls.
         * @see `discuss.call.background`._get_store_data()
         *
         * @type {{ id: number, name: string, url: string }[]}
         */
        this.call_backgrounds = [];
        this.ringingChannels = fields.Many("discuss.channel");
        this.onChange(
            () => [this.ringingChannels.length > 0],
            function onChangeRingingChannels(hasRingingChannels) {
                if (hasRingingChannels) {
                    this.soundEffects.play("call-invitation", { loop: true });
                    return () => this.soundEffects.stop("call-invitation");
                }
            },
            { immediate: true }
        );
        this.nextTalkingTime = 1;
        this.fullscreenChannel = fields.One("discuss.channel");
        this._hasFullscreenUrl = this.computed(() =>
            this.discuss?.thread?.channel?.eq(this.fullscreenChannel)
        );
        this.onChange(
            () => [this._hasFullscreenUrl],
            function onChangeHasFullscreenUrl() {
                if (!this.discuss?.hasRestoredThread) {
                    return;
                }
                this._hasFullscreenUrlOnUpdate();
            },
            { immediate: true }
        );
        /**
         * Shareable link of the full-screen call, mirrored in the address bar while its meeting
         * view is open (and `undefined` otherwise). Depending on both the call and the full-screen
         * state, this recomputes whenever either changes — including when the invitation link
         * resolves (channel uuid loads) — so the address bar stays in sync no matter the order in
         * which they settle as a meeting starts. The patched {@link router.stateToUrl} renders the
         * mirrored value; the push here recomputes the address bar.
         *
         * Only for logged-in users: on the public meeting page the address bar already holds the
         * invitation link, and rewriting it through the web-client router (which has no action
         * state there) would clobber that link and lock the guest out on reload.
         */
        this.onChange(
            () => [this.shareUrl],
            function onChangeShareUrl(shareUrl) {
                if (!this.discuss?.hasRestoredThread) {
                    return;
                }
                callShareUrl = shareUrl;
                router.replaceState({ fullscreen: this._hasFullscreenUrl ? true : undefined });
            },
            { immediate: true }
        );
        this.meetingViewOpened = false;
    },
    get shareUrl() {
        return this.self_user && this.rtc?.isFullscreen
            ? this.rtc.localChannel?.invitationLink
            : undefined;
    },
    _hasFullscreenUrlOnUpdate() {
        if (callShareUrl) {
            return;
        }
        router.pushState({ fullscreen: this._hasFullscreenUrl ? true : undefined });
    },
    initialize() {
        super.initialize(...arguments);
        this.rtc.start();
    },
    sortMembers(m1, m2) {
        const m1HasRtc = Boolean(m1.rtcSession);
        const m2HasRtc = Boolean(m2.rtcSession);
        if (m1HasRtc === m2HasRtc) {
            /**
             * If raisingHand is falsy, it gets an Infinity value so that when
             * we sort by [oldest/lowest-value]-first, falsy values end up last.
             */
            const m1RaisingValue = m1.rtcSession?.raisingHand || Infinity;
            const m2RaisingValue = m2.rtcSession?.raisingHand || Infinity;
            if (m1HasRtc && m1RaisingValue !== m2RaisingValue) {
                return m1RaisingValue - m2RaisingValue;
            } else {
                return super.sortMembers(m1, m2);
            }
        } else {
            return m2HasRtc - m1HasRtc;
        }
    },
};
patch(Store.prototype, StorePatch);
