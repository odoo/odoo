import { useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { useService } from "@web/core/utils/hooks";
import { DynamicPlaceholderPopover } from "./dynamic_placeholder_popover";

export function useDynamicPlaceholder(elementRef, elementRefPosition) {
    const TRIGGER_KEY = "#";
    const props = useProps();
    const triggerKeyReplaceRegex = new RegExp(`${TRIGGER_KEY}$`);
    let closeCallback;
    let positionCallback;
    let openedFieldElement;
    const popover = usePopover(DynamicPlaceholderPopover, {
        onClose: () => {
            openedFieldElement?.classList.remove("o-dynamic-placeholder-open");
            openedFieldElement = null;
            closeCallback?.();
        },
        onPositioned: (popper, position) => positionCallback?.(popper, position),
    });
    const notification = useService("notification");

    let modelField = null;

    const onDynamicPlaceholderValidate = function (path, defaultValue) {
        const element = elementRef();
        if (!element) {
            return;
        }
        let rangeIndex = parseInt(element.getAttribute("data-oe-dynamic-placeholder-range-index"));
        // When the user cancel/close the popover, the path is empty.
        if (path) {
            defaultValue = defaultValue.replace("|||", "");
            const dynamicPlaceholder = ` {{object.${path}${
                defaultValue?.length ? ` ||| ${defaultValue}` : ""
            }}}`;
            const baseValue = element.value;
            const splitedValue = [baseValue.slice(0, rangeIndex), baseValue.slice(rangeIndex)];
            const newValue =
                splitedValue[0].replace(triggerKeyReplaceRegex, "") +
                dynamicPlaceholder +
                splitedValue[1];
            const changes = { [props.name]: newValue };
            props.record.update(changes);
            element.value = newValue;

            // -1 to take the removal of the trigger key char into account
            rangeIndex += dynamicPlaceholder.length - 1;
            element.setSelectionRange(rangeIndex, rangeIndex);
            element.removeAttribute("data-oe-dynamic-placeholder-range-index");
        }
    };
    const onDynamicPlaceholderClose = function () {
        elementRef()?.focus();
    };

    /**
     * Open a Model Field Selector which can select fields to create a dynamic
     * placeholder string in the Input with or without a default text value.
     *
     * @public
     * @param {Object} opts
     * @param {function} opts.validateCallback
     * @param {function} opts.closeCallback
     * @param {function} [opts.positionCallback]
     */
    async function open(opts) {
        const recordData = props.record.data;
        const model = (modelField && recordData[modelField]) || recordData.model;
        if (!model) {
            return notification.add(
                _t("You need to select a model before opening the dynamic placeholder selector."),
                { type: "danger" }
            );
        }
        closeCallback = opts.closeCallback;
        positionCallback = opts.positionCallback;
        openedFieldElement = elementRefPosition()?.closest(".o_field_widget");
        openedFieldElement?.classList.add("o-dynamic-placeholder-open");
        popover.open(elementRefPosition(), {
            resModel: model,
            validate: opts.validateCallback,
        });
    }
    async function onKeydown(ev) {
        const element = elementRef();
        if (ev.target === element && ev.key === TRIGGER_KEY) {
            const currentRangeIndex = element.selectionStart;
            // +1 to take the trigger key char into account
            element.setAttribute("data-oe-dynamic-placeholder-range-index", currentRangeIndex + 1);
            await open({
                validateCallback: onDynamicPlaceholderValidate,
                closeCallback: onDynamicPlaceholderClose,
            });
        }
    }
    function updateModel(model_name_location) {
        modelField = model_name_location;
    }

    return {
        updateModel: updateModel,
        onKeydown: onKeydown,
        setElementRef: (er) => (elementRef = er),
        open: open,
    };
}
