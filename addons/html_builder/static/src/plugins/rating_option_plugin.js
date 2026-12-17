import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin } from "@html_editor/plugin";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { clamp } from "@web/core/utils/numbers";

export class RatingOptionPlugin extends Plugin {
    static id = "ratingOption";
    static dependencies = ["history", "media", "builderActions"];
    /** @type {import("plugins").BuilderResources} */
    resources = {
        so_content_addition_selectors: [".s_rating"],
        builder_actions: {
            SetIconsAction,
            CustomIconAction,
            ActiveIconsNumberAction,
            TotalIconsNumberAction,
            RatingColorAction,
        },
    };

    setup() {
        // Update the score by clicking directly on the icons
        this.addDomListener(this.editable, "click", (ev) => {
            const clickedIconEl = ev.target.closest(".s_rating_icons i");
            if (clickedIconEl) {
                this.onRatingClick(clickedIconEl);
            }
        });
    }

    onRatingClick(clickedIconEl) {
        const ratingEl = clickedIconEl.closest(".s_rating");
        const clickedScore = [...getAllIcons(ratingEl)].indexOf(clickedIconEl) + 1;
        // Clicking the icon of the current score sets the score to 0
        const newScore = clickedScore === getActiveIcons(ratingEl).length ? 0 : clickedScore;
        this.dependencies.builderActions.applyAction("activeIconsNumber", {
            editingElement: ratingEl,
            value: newScore,
        });
    }
}

export class SetIconsAction extends BuilderAction {
    static id = "setIcons";
    apply({ editingElement, params: { mainParam: iconParam } }) {
        editingElement.dataset.ratingIcon = iconParam;
        delete editingElement.dataset.activeCustomIcon;
        delete editingElement.dataset.inactiveCustomIcon;
        delete editingElement.dataset.activeCustomIconFilled;
        delete editingElement.dataset.inactiveCustomIconFilled;
        renderIcons(editingElement);
    }
    isApplied({ editingElement, params: { mainParam: iconParam } }) {
        return getIconType(editingElement) === iconParam;
    }
}
export class CustomIconAction extends BuilderAction {
    static id = "customIcon";
    static dependencies = ["media"];
    async load({ editingElement, params: { mainParam: customParam } }) {
        return new Promise((resolve) => {
            const isCustomActive = customParam === "customActiveIcon";
            const media = document.createElement("i");
            media.className = isCustomActive
                ? getActiveCustomIcons(editingElement)
                : getInactiveCustomIcons(editingElement);
            const mediaDialogParams = {
                visibleTabs: ["ICONS"],
                media,
                save: (icon) => {
                    resolve(icon);
                },
            };
            const onClose = this.dependencies.media.openMediaDialog(
                mediaDialogParams,
                this.editable
            );
            onClose.then(resolve);
        });
    }
    apply({ editingElement, loadResult: savedIconEl, params: { mainParam: customParam } }) {
        if (!savedIconEl) {
            return;
        }
        const isCustomActive = customParam === "customActiveIcon";
        const customIcon = savedIconEl.dataset.icon;
        const activeIconEls = getActiveIcons(editingElement);
        const inactiveIconEls = getInactiveIcons(editingElement);
        const iconEls = isCustomActive ? activeIconEls : inactiveIconEls;
        const isFilled = savedIconEl.classList.contains("oi-filled");
        iconEls.forEach((iconEl) => {
            iconEl.dataset.icon = customIcon;
            iconEl.classList.toggle("oi-filled", isFilled);
        });
        const oiActiveCustomIcons =
            activeIconEls.length > 0 ? activeIconEls[0].getAttribute("data-icon") : customIcon;
        const oiInactiveCustomIcons =
            inactiveIconEls.length > 0 ? inactiveIconEls[0].getAttribute("data-icon") : customIcon;
        editingElement.dataset.activeCustomIcon = oiActiveCustomIcons;
        editingElement.dataset.inactiveCustomIcon = oiInactiveCustomIcons;
        const areActiveFilled = isCustomActive
            ? isFilled
            : activeIconEls[0]?.classList.contains("oi-filled") ??
              areActiveIconsFilled(editingElement);
        const areInactiveFilled = isCustomActive
            ? inactiveIconEls[0]?.classList.contains("oi-filled") ??
              areInactiveIconsFilled(editingElement)
            : isFilled;
        editingElement.dataset.activeCustomIconFilled = areActiveFilled;
        editingElement.dataset.inactiveCustomIconFilled = areInactiveFilled;
        editingElement.dataset.ratingIcon = "dark_mode";
    }
}
export class RatingColorAction extends BuilderAction {
    static id = "ratingColor";
    apply({ editingElement }) {
        renderIcons(editingElement.closest(".s_rating"));
    }
}
export class ActiveIconsNumberAction extends BuilderAction {
    static id = "activeIconsNumber";
    apply({ editingElement, value }) {
        const nbActiveIcons = parseInt(value);
        const nbTotalIcons = getAllIcons(editingElement).length;
        createIcons({
            editingElement: editingElement,
            nbActiveIcons: nbActiveIcons,
            nbTotalIcons: nbTotalIcons,
        });
        updateAriaLabel({ editingElement, nbActiveIcons, nbTotalIcons });
    }
    getValue({ editingElement }) {
        return getActiveIcons(editingElement).length;
    }
}
export class TotalIconsNumberAction extends BuilderAction {
    static id = "totalIconsNumber";
    apply({ editingElement, value }) {
        const nbTotalIcons = Math.max(parseInt(value), 1);
        const nbActiveIcons = getActiveIcons(editingElement).length;
        createIcons({
            editingElement: editingElement,
            nbActiveIcons: nbActiveIcons,
            nbTotalIcons: nbTotalIcons,
        });
        updateAriaLabel({ editingElement, nbActiveIcons, nbTotalIcons });
    }
    getValue({ editingElement }) {
        return getAllIcons(editingElement).length;
    }
}

registry.category("builder-plugins").add(RatingOptionPlugin.id, RatingOptionPlugin);

function createIcons({ editingElement, nbActiveIcons, nbTotalIcons }) {
    const activeIconEl = editingElement.querySelector(".s_rating_active_icons");
    const inactiveIconEl = editingElement.querySelector(".s_rating_inactive_icons");
    const iconEls = getAllIcons(editingElement);
    [...iconEls].forEach((iconEl) => iconEl.remove());
    for (let i = 0; i < nbTotalIcons; i++) {
        const targetEl = i < nbActiveIcons ? activeIconEl : inactiveIconEl;
        const starEl = document.createElement("i");
        starEl.role = "presentation";
        starEl.setAttribute("aria-hidden", "true");
        targetEl.appendChild(starEl);
        targetEl.appendChild(document.createTextNode(" "));
    }
    renderIcons(editingElement);
}
function updateAriaLabel({ editingElement, nbActiveIcons, nbTotalIcons }) {
    editingElement.querySelector(".s_rating_icons")?.setAttribute(
        "aria-label",
        _t("%(nbActiveIcons)s out of %(nbTotalIcons)s stars", {
            nbActiveIcons: clamp(parseInt(nbActiveIcons), 0, nbTotalIcons),
            nbTotalIcons,
        })
    );
}
function getActiveCustomIcons(editingElement) {
    return editingElement.dataset.activeCustomIcon || "";
}
function getActiveIcons(editingElement) {
    return editingElement.querySelectorAll(".s_rating_active_icons > i");
}
function getAllIcons(editingElement) {
    return editingElement.querySelectorAll(".s_rating_icons i");
}
function getIconType(editingElement) {
    return editingElement.dataset.ratingIcon;
}
function getInactiveCustomIcons(editingElement) {
    return editingElement.dataset.inactiveCustomIcon || "";
}
function getInactiveIcons(editingElement) {
    return editingElement.querySelectorAll(".s_rating_inactive_icons  > i");
}
function renderIcons(editingElement) {
    const iconType = getIconType(editingElement);
    const activeIconName = getActiveCustomIcons(editingElement) || iconType;
    const inactiveIconName = getInactiveCustomIcons(editingElement) || iconType;
    const activeIconClass = areActiveIconsFilled(editingElement) ? "oi oi-filled" : "oi";
    const inactiveIconClass = areInactiveIconsFilled(editingElement) ? "oi oi-filled" : "oi";

    const activeIconEls = getActiveIcons(editingElement);
    const inactiveIconEls = getInactiveIcons(editingElement);
    activeIconEls.forEach((activeIconEl) => {
        activeIconEl.className = activeIconClass;
        activeIconEl.dataset.icon = activeIconName;
    });
    inactiveIconEls.forEach((inactiveIconEl) => {
        inactiveIconEl.className = inactiveIconClass;
        inactiveIconEl.dataset.icon = inactiveIconName;
    });
}
function areActiveIconsFilled(editingElement) {
    return editingElement.dataset.activeCustomIconFilled !== "false";
}
function areInactiveIconsFilled(editingElement) {
    const { inactiveCustomIconFilled } = editingElement.dataset;
    if (inactiveCustomIconFilled) {
        return inactiveCustomIconFilled === "true";
    }
    // With no picked fill, they are filled, except standard icons of the active
    // icons' color: hollow, so that both groups stay distinct.
    return !(hasStandardIcons(editingElement) && haveSameIconColor(editingElement));
}
function hasStandardIcons(editingElement) {
    return getIconType(editingElement) !== "dark_mode";
}
function haveSameIconColor(editingElement) {
    const [activeColor, inactiveColor] = ["active", "inactive"].map(
        (group) => getComputedStyle(editingElement.querySelector(`.s_rating_${group}_icons`)).color
    );
    return activeColor === inactiveColor;
}
