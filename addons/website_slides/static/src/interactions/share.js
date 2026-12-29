import { usePlugin } from "@odoo/owl";
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { exprToBoolean } from "@web/core/utils/strings";

import { SlideShareDialog } from "../js/public/components/slide_share_dialog/slide_share_dialog";
import { WebsiteSlidesPlugin } from "@website_slides/js/slides_course_plugin";

export class Share extends Interaction {
    static selector = ".o_wslides_share";
    dynamicContent = {
        _root: { "t-on-click.prevent.stop": this.onClick },
    };

    setup() {
        if (this.isFullscreen()) {
            this.websiteSlides = usePlugin(WebsiteSlidesPlugin);
            this.slide = this.websiteSlides.data.slide;
        }
    }

    isFullscreen() {
        return document.querySelector(".o_wslides_fs_main");
    }

    getDocumentMaxPage() {
        const iframe = document.querySelector("iframe.o_wslides_iframe_viewer");
        const iframeDocument = iframe.contentWindow.document;
        return parseInt(iframeDocument.querySelector("#page_count").innerText);
    }

    /**
     * @param {MouseEvent} ev
     */
    onClick(ev) {
        const slide = this.isFullscreen() ? this.slide : ev.currentTarget.dataset;
        const isDocumentSlide = slide.category === "document";
        const embedUrl =
            isDocumentSlide && slide.embedCode
                ? this.isFullscreen()
                    ? slide.embedUrl
                    : slide.embedCode.slice(
                          slide.embedCode.indexOf('src="') + 5,
                          slide.embedCode.indexOf('"', slide.embedCode.indexOf('src="') + 5)
                      )
                : undefined;
        this.services.dialog.add(SlideShareDialog, {
            category: slide.category,
            documentMaxPage:
                Number(
                    isDocumentSlide &&
                        embedUrl &&
                        new URL(embedUrl, window.location.href).origin === window.location.origin &&
                        this.getDocumentMaxPage()
                ) || 0,
            emailSharing:
                typeof slide.emailSharing === "string"
                    ? exprToBoolean(slide.emailSharing)
                    : Boolean(slide.emailSharing),
            embedCode: slide.embedCode || "",
            id: parseInt(slide.id),
            isChannel: slide.isChannel === "True",
            name: slide.name,
            url: slide.websiteShareUrl || slide.url,
            ...(this.isFullscreen() && { isFullscreen: true }),
        });
    }
}

registry.category("public.interactions").add("website_slides.share", Share);
