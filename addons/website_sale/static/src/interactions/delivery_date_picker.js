import { registry } from '@web/core/registry';
import { formatDate } from '@web/core/l10n/dates';
import { rpc } from '@web/core/network/rpc';
import { Interaction } from '@web/public/interaction';

const { DateTime } = luxon;

export class DeliveryDatePicker extends Interaction {
    static selector = '.o_website_sale_delivery_date_picker';

    start() {
        const deliveryMethod = this.el.closest('[name="o_delivery_method"]');
        this.deliveryRadio = deliveryMethod.querySelector('input[name="o_delivery_radio"]');
        this.availableDates = JSON.parse(this.el.dataset.deliveryEstimateDates);
        const locale = document.documentElement.getAttribute('lang') || 'en-US';
        const firstDate = DateTime.fromISO(this.availableDates[0], { locale });
        const lastDate = DateTime.fromISO(this.availableDates[this.availableDates.length - 1]);
        const selectedDate = this.el.dataset.selectedDeliveryDate;
        const defaultDate = this.availableDates.includes(selectedDate) ? DateTime.fromISO(selectedDate, { locale }) : firstDate;
        this.registerCleanup(
            this.services.datetime_picker.create(
                {
                    target: this.el,
                    format: 'MMM d, yyyy',
                    pickerProps: {
                        value: defaultDate,
                        type: 'date',
                        minDate: firstDate,
                        maxDate: lastDate,
                        isDateValid: this._isDateValid.bind(this),
                    },
                    onChange: () => {
                        // Make sure that the delivery method we're modifying is the selected one
                        this.deliveryRadio.click();
                    },
                    onApply: async (deliveryDate) => {
                        if (this._isDateValid(deliveryDate)) {
                            await this.waitFor(
                                rpc("/website_sale/set_delivery_date", {
                                    delivery_date: formatDate(deliveryDate, {
                                        format: "yyyy-MM-dd",
                                    }),
                                }),
                            );
                        }
                    },
                    getInputs: () => [
                        this.el.querySelector('[name=estimated_delivery]'),
                    ],
                },
            ).enable()
        );
    }

    /**
    * Check if the date is valid for this delivery method.
    *
    * @param {DateTime} date
    * @private
    */
    _isDateValid(date) {
        return this.availableDates.includes(date.toISODate());
    }
}

registry.category('public.interactions').add('website_sale.daterange_picker', DeliveryDatePicker);
