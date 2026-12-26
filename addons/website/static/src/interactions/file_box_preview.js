import { getFileBoxFileModel } from "@html_editor/utils/file";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export class FileBoxPreview extends Interaction {
    static selector = ".o_file_box";
    dynamicContent = {
        ".o_file_image": {
            "t-on-click": this.onFileImageClick,
        },
    };

    setup() {
        this.fileViewer = this.services.fileViewer();
        this.registerCleanup(() => this.fileViewer.close());
    }

    onFileImageClick() {
        const fileModel = getFileBoxFileModel(this.el);
        if (fileModel.isViewable) {
            this.fileViewer.open(fileModel);
        } else {
            // Let the browser download the file, like when clicking its name.
            this.el.querySelector(".o_file_name_container a").click();
        }
    }
}

registry.category("public.interactions").add("website.file_box_preview", FileBoxPreview);
