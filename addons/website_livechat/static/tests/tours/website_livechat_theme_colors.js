import { editComposer, clickSend } from "@im_livechat/../tests/tours/livechat_tour_utils";
import { registry } from "@web/core/registry";

// Set by the test from the website palette: o-color-1 and o-color-2.
const PRIMARY = "rgb(17, 34, 51)";
const SECONDARY = "rgb(68, 85, 102)";
const WHITE = "rgb(255, 255, 255)";

/** Any CSS color as "rgb(r, g, b)", as the screen shows it (oklch included). */
function toRgb(color) {
    const context = document.createElement("canvas").getContext("2d");
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
    return `rgb(${r}, ${g}, ${b})`;
}

function checkColor(label, actual, expected) {
    if (toRgb(actual) !== toRgb(expected)) {
        throw new Error(`${label}: expected ${expected}, got ${actual}`);
    }
}

/** The bubble has the color the embed derives for its role (livechat_theme_colors.css). */
function checkBubble(bubble, role) {
    const expected = {
        primary: `oklch(from ${PRIMARY} 0.87 min(c, 0.06) h)`,
        secondary: `oklch(from ${SECONDARY} 0.95 min(c, 0.04) h)`,
    }[role];
    const probe = document.createElement("div");
    probe.style.backgroundColor = expected;
    document.body.append(probe);
    const expectedColor = getComputedStyle(probe).backgroundColor;
    probe.remove();
    checkColor(`${role} bubble`, getComputedStyle(bubble).backgroundColor, expectedColor);
}

registry.category("web_tour.tours").add("website_livechat_theme_colors", {
    steps: () => [
        {
            content: "The live chat button has the theme's primary color",
            trigger: ".o-livechat-root:shadow .o-livechat-LivechatButton",
            run() {
                const style = getComputedStyle(this.anchor);
                checkColor("button background", style.backgroundColor, PRIMARY);
                checkColor("button text", style.color, WHITE);
                this.anchor.click();
            },
        },
        {
            content: "The window header has the theme's primary color",
            trigger: ".o-livechat-root:shadow .o-mail-ChatWindow-header",
            run() {
                checkColor("header background", getComputedStyle(this.anchor).backgroundColor, PRIMARY);
            },
        },
        {
            // Before sending: some modules hide the welcome message once the visitor posts.
            content: "The operator's welcome message has the bubble color derived from the theme",
            trigger: ".o-livechat-root:shadow .o-mail-ChatWindow .o-mail-Message-bubble.o-blue",
            run() {
                checkBubble(this.anchor, "secondary");
            },
        },
        editComposer("Hello, I need help"),
        {
            content: "The send button has the theme's primary color",
            trigger: ".o-livechat-root:shadow .o-mail-Composer button.o-sendMessageActive[aria-label='Send']:enabled",
            async run() {
                // The circle background fades in (`$btn-transition`).
                await Promise.all(
                    this.anchor.getAnimations({ subtree: true }).map((animation) => animation.finished)
                );
                checkColor("send button", getComputedStyle(this.anchor, "::before").backgroundColor, PRIMARY);
                checkColor("send icon", getComputedStyle(this.anchor).color, WHITE);
            },
        },
        clickSend(),
        {
            content: "The visitor's message has the bubble color derived from the theme",
            trigger: ".o-livechat-root:shadow .o-mail-ChatWindow .o-mail-Message-bubble.o-green",
            run() {
                checkBubble(this.anchor, "primary");
            },
        },
    ],
});
