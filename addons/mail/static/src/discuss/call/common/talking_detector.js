export class TalkingDetector {
    /** Length in ms of the window in which talking time is measured. */
    static WINDOW_MS = 4000;
    /** Share of the window spent talking that shows the suggestion. */
    static DUTY_CYCLE_THRESHOLD = 0.8;
    /** Silence in ms after which the suggestion hides. */
    static AUTO_HIDE_DELAY_MS = 20000;

    static now() {
        return performance.now();
    }

    /** @type {{ start: number, end: number }[]} */
    _bursts = [];
    /** @type {number|null} */
    _burstStart = null;
    /** @type {number|undefined} */
    _timer;
    /** @type {number|undefined} */
    _autoHideTimer;

    /**
     * @param {import("models").Rtc} rtc
     * @param {import("models").RtcSession} session
     */
    constructor(rtc, session) {
        this.rtc = rtc;
        session.onChange(
            () => [
                session.isTalking,
                session.is_muted && !session.is_deaf && !rtc.store.settings.usePushToTalk,
            ],
            (isTalking, canSuggest) => this._onStateChange(isTalking, canSuggest)
        );
    }

    _shouldTrackTalking() {
        return (
            !this.rtc.isTalkWhileMutedSuggestionDismissed &&
            !this.rtc.isTalkWhileMutedSuggestionDisabled
        );
    }

    /**
     * @param {boolean} isTalking
     * @param {boolean} canSuggest whether self is muted, not deafened and not using push-to-talk
     */
    _onStateChange(isTalking, canSuggest) {
        if (!canSuggest) {
            this.reset();
            return;
        }
        if (this.rtc.showTalkWhileMutedSuggestion) {
            if (isTalking) {
                this._clearAutoHideTimer();
            } else {
                this._startAutoHideTimer();
            }
            return;
        }
        if (!this._shouldTrackTalking()) {
            return;
        }
        this._clearTimer();
        const now = TalkingDetector.now();
        if (isTalking && this._burstStart === null) {
            this._burstStart = now;
        } else if (!isTalking && this._burstStart !== null) {
            this._bursts.push({ start: this._burstStart, end: now });
            this._burstStart = null;
        }
        this._evaluate(now);
    }

    /** @param {number} now */
    _evaluate(now) {
        const windowStart = now - TalkingDetector.WINDOW_MS;
        this._bursts = this._bursts.filter((burst) => burst.end > windowStart);
        let talkingTime = 0;
        for (const burst of this._bursts) {
            const talkingStart = Math.max(burst.start, windowStart);
            talkingTime += burst.end - talkingStart;
        }
        if (this._burstStart !== null) {
            const talkingStart = Math.max(this._burstStart, windowStart);
            talkingTime += now - talkingStart;
        }
        const thresholdMs = TalkingDetector.DUTY_CYCLE_THRESHOLD * TalkingDetector.WINDOW_MS;
        if (talkingTime >= thresholdMs) {
            this.rtc.showTalkWhileMutedSuggestion = true;
            if (this._burstStart === null) {
                this._startAutoHideTimer();
            }
            this._burstStart = null;
            return;
        }
        // ensure evaluation even if no future state change occurs
        if (this._burstStart !== null) {
            const delay = Math.max(0, thresholdMs - talkingTime);
            this._timer = setTimeout(() => {
                this._timer = undefined;
                this._evaluate(TalkingDetector.now());
            }, delay);
        }
    }

    _startAutoHideTimer() {
        this._clearAutoHideTimer();
        this._autoHideTimer = setTimeout(() => {
            this._autoHideTimer = undefined;
            this.rtc.showTalkWhileMutedSuggestion = false;
        }, TalkingDetector.AUTO_HIDE_DELAY_MS);
    }

    _clearAutoHideTimer() {
        clearTimeout(this._autoHideTimer);
        this._autoHideTimer = undefined;
    }

    _clearTimer() {
        clearTimeout(this._timer);
        this._timer = undefined;
    }

    reset() {
        this._clearTimer();
        this._clearAutoHideTimer();
        this._bursts = [];
        this._burstStart = null;
        this.rtc.showTalkWhileMutedSuggestion = false;
        this.rtc.isTalkWhileMutedSuggestionDismissed = false;
    }
}
