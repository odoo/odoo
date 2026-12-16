import { onMounted, useScope } from "@odoo/owl";

export function useDelayedFocus(inputRef) {
    const scope = useScope();
    onMounted(async () => {
        const input = inputRef();
        const dialogContent = input.closest(".modal-content");
        // The click toggles the dropdown: don't open it automatically if the
        // user already interacted with the input during the animation.
        let interacted = false;
        const onInteraction = () => (interacted = true);
        input.addEventListener("pointerdown", onInteraction);
        input.addEventListener("keydown", onInteraction);
        await Promise.allSettled(
            dialogContent.getAnimations().map((animation) => animation.finished)
        );
        input.removeEventListener("pointerdown", onInteraction);
        input.removeEventListener("keydown", onInteraction);
        if (!scope.isDestroyed() && !interacted) {
            input.click();
        }
    });
}
