import { getFileBoxFileModel, isFileMissing, showMissingFileDialog } from "@html_editor/utils/file";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export class FileBoxPreview extends Interaction {
    static selector = ".o_file_box";
    dynamicContent = {
        ".o_file_image, .o_file_name_container a": {
            "t-on-click.prevent.stop": this.locked(this.onClick),
        },
        ".o_file_image": {
            "t-on-keydown": this.onKeydown,
            "t-att-role": () => "button",
            "t-att-tabindex": () => "0",
        },
    };

    setup() {
        this.fileViewer = this.services.fileViewer();
        this.registerCleanup(() => this.fileViewer.close());
    }

    async onClick(ev) {
        const clickedEl = ev.currentTarget;
        const fileModel = getFileBoxFileModel(this.el);
        if (await this.waitFor(isFileMissing(fileModel))) {
            showMissingFileDialog(this.services.dialog, {
                title: _t("Missing File"),
                body: _t("Sorry, the file %s is no longer available.", fileModel.name),
            });
        } else if (clickedEl.matches(".o_file_image") && fileModel.isViewable) {
            this.fileViewer.open(fileModel, undefined, () => clickedEl.focus());
        } else {
            browser.location.assign(this.el.querySelector(".o_file_name_container a").href);
        }
    }

    onKeydown(ev) {
        if (["Enter", " "].includes(ev.key)) {
            ev.preventDefault();
            ev.currentTarget.click();
        }
    }
}

registry.category("public.interactions").add("website.file_box_preview", FileBoxPreview);
