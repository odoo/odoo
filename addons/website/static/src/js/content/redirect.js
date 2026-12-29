/**
 * This script, served with frontend pages for internal users, displays buttons
 * in the top left corner to provide them an access to their odoo backend.
 * In the case of the page being viewed in the website_preview client action,
 * it hides the link to the backend from the user dropdown.
 */
document.addEventListener("DOMContentLoaded", () => {
    if (!window.frameElement) {
        const frontendToBackendNavEl = document.querySelector(".o_frontend_to_backend_nav");
        if (frontendToBackendNavEl) {
            frontendToBackendNavEl.classList.add("d-flex");
            frontendToBackendNavEl.classList.remove("d-none");
        }
        // Auto redirect to frontend if edit/translation mode is requested
        const currentUrl = new URL(window.location.href);
        currentUrl.pathname = `/@${currentUrl.pathname}`;
        if (
            currentUrl.searchParams.get("enable_editor") ||
            currentUrl.searchParams.get("edit_translations")
        ) {
            document.body.innerHTML = "";
            window.location.replace(currentUrl.href);
            return;
        }
        const backendEditBtnEl = document.querySelector(".o_frontend_to_backend_edit_btn");
        if (backendEditBtnEl) {
            backendEditBtnEl.href = currentUrl.href;
            document.addEventListener(
                "keydown",
                (ev) => {
                    if (ev.key === "a" && ev.altKey) {
                        currentUrl.searchParams.set("enable_editor", 1);
                        currentUrl.searchParams.set("edit_translations", 1);
                        window.location.replace(currentUrl.href);
                    }
                },
                true
            );
        }
    } else {
        const backendUserDropdownLinkEl = document.getElementById("o_backend_user_dropdown_link");
        if (backendUserDropdownLinkEl) {
            backendUserDropdownLinkEl.classList.add("d-none");
            backendUserDropdownLinkEl.classList.remove("d-flex");
        }
    }
});
