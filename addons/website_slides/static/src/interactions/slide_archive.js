import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

export class SlideArchive extends Interaction {
    static selector = ".o_wslides_js_slide_archive";
    dynamicContent = {
        _root: {
            "t-on-click.prevent": this.openDialog,
        },
    };

    openDialog() {
        const slideId = this.el.dataset.slideId;
        this.services.dialog.add(ConfirmationDialog, {
            title: _t("Archive Content"),
            body: _t("Are you sure you want to archive this content?"),
            confirmLabel: _t("Archive"),
            confirm: async () => {
                /**
                 * Calls 'archive' on slide controller and then visually removes the slide dom element
                 */
                const isArchived = await this.waitFor(rpc("/slides/slide/archive", { slide_id: slideId, }));
                if (isArchived) {
                    this.el.closest(".o_wslides_slides_list_slide")?.remove();
                }
            },
            cancel: () => { },
        });
    }
}

registry
    .category("public.interactions")
    .add("website_slides.slide_archive", SlideArchive);
