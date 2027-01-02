import { browser } from "@web/core/browser/browser";
import { isBrowserChrome, isMobileOS } from "@web/core/browser/feature_detection";
import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { EventBus, whenReady } from "@odoo/owl";

function isEditable(element) {
    return element.matches('input,textarea,[contenteditable="true"]');
}

function makeBarcodeInput() {
    const inputEl = document.createElement('input');
    inputEl.setAttribute("style", "position:fixed;top:50%;transform:translateY(-50%);z-index:-1;opacity:0");
    inputEl.setAttribute("autocomplete", "off");
    inputEl.setAttribute("inputmode", "none"); // magic! prevent native keyboard from popping
    inputEl.classList.add("o-barcode-input");
    inputEl.setAttribute('name', 'barcode');
    return inputEl;
}

const REGEX_END_CHARACTER = /[\n|\t|;]/;

export const barcodeService = {
    // Keys from a barcode scanner are usually processed as quick as possible,
    // but some scanners can use an intercharacter delay (we support <= 50 ms)
    maxTimeBetweenKeysInMs: session.max_time_between_keys_in_ms || 150,

    // this is done here to make it easily mockable in mobile tests
    isMobileChrome: isMobileOS() && isBrowserChrome(),

    cleanBarcode: function(barcode) {
        return barcode.replace(/Alt|Shift|Control|\x00/g, '');
    },

    start() {
        const bus = new EventBus();
        let timeout = null;

        let bufferedBarcode = "";
        let barcodeInput = null;

        function handleBarcode(barcode) {
            bus.trigger('barcode_scanned', {barcode});
        }

        /**
         * check if we have a barcode, and trigger appropriate events
         */
        function checkBarcode(ev) {
            let str = barcodeInput ? barcodeInput.value : bufferedBarcode;
            str = barcodeService.cleanBarcode(str);
            if (str.length >= 3) {
                if (ev) {
                    ev.preventDefault();
                }
                for (let scannedCode of str.split(RegExp(REGEX_END_CHARACTER)).filter(Boolean)) {
                    handleBarcode(scannedCode);
                }
            }
            if (barcodeInput) {
                barcodeInput.value = "";
                barcodeInput.setAttribute("inputmode", "none");
            }
            bufferedBarcode = "";
        }

        function keydownHandler(ev) {
            if (!ev.key) {
                // Chrome may trigger incomplete keydown events under certain circumstances.
                // E.g. when using browser built-in autocomplete on an input.
                // See https://stackoverflow.com/questions/59534586/google-chrome-fires-keydown-event-when-form-autocomplete
                return;
            }
            // Ignore 'Shift', 'Escape', 'Backspace', 'Insert', 'Delete', 'Home', 'End', Arrow*, F*, Page*, ...
            // meta is often used for UX purpose (like shortcuts)
            // Notes:
            // - shiftKey is not ignored because it can be used by some barcode scanner for digits.
            // - altKey/ctrlKey are not ignored because it can be used in some barcodes (e.g. GS1 separator)
            const isSpecialKey = !['Control', 'Alt'].includes(ev.key) && (ev.key.length > 1 || ev.metaKey);
            const isEndCharacter = ev.key.match(/(Enter|Tab)/);

            // Don't catch non-printable keys except 'enter' and 'tab'
            if (isSpecialKey && !isEndCharacter) {
                return;
            }

            // Don't catch events targeting elements that are editable because we
            // have no way of redispatching 'genuine' key events. Resent events
            // don't trigger native event handlers of elements. So this means that
            // our fake events will not appear in eg. an <input> element.
            if (ev.target !== barcodeInput && isEditable(ev.target)) {
                return;
            }

            clearTimeout(timeout);
            if (isEndCharacter) {
                checkBarcode(ev);
            } else {
                bufferedBarcode += ev.key;
                timeout = setTimeout(checkBarcode, barcodeService.maxTimeBetweenKeysInMs);
            }
        }

        function mobileChromeHandler(ev) {
            if (document.activeElement && !document.activeElement.matches('input:not([type]), input[type="text"], textarea, [contenteditable], ' +
                '[type="email"], [type="number"], [type="password"], [type="tel"], [type="search"]')) {
                barcodeInput.focus();
                // Some devices send the barcode or the RFID tags through the Android
                // keyboard, after the trigger key. The keyboard ignores the input if
                // inputmode is "none".
                // Do not change inputmode on another key (character, Shift): the scan is
                // in progress, and the keyboard can open and delay the next characters.
                if (ev.key === "Unidentified") {
                    browser.requestAnimationFrame(() =>
                        barcodeInput.setAttribute("inputmode", "text")
                    );
                }
            }
        }

        function inputHandler() {
            const isEndCharacter = barcodeInput.value.slice(-1).match(REGEX_END_CHARACTER);;

            clearTimeout(timeout);
            if (isEndCharacter) {
                checkBarcode();
            } else {
                timeout = setTimeout(checkBarcode, barcodeService.maxTimeBetweenKeysInMs);
            }
        }

        whenReady(() => {
            if (barcodeService.isMobileChrome) {
                barcodeInput = makeBarcodeInput();
                document.body.appendChild(barcodeInput);
                barcodeInput.addEventListener('input', inputHandler);

                document.body.addEventListener('keydown', mobileChromeHandler);
            } else {
                document.body.addEventListener('keydown', keydownHandler);
            }
        });

        return {
            bus,
            cleanBarcode: barcodeService.cleanBarcode,
        };
    },
};

registry.category("services").add("barcode", barcodeService);
