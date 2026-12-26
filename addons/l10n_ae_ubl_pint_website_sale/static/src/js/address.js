/** @odoo-module **/

import websiteSaleAddress from '@website_sale/js/address';

websiteSaleAddress.include({
    async _changeCountry(ev) {
        const res = await this._super(...arguments);
        const eInvoicingInfo = this.addressForm.querySelector('#l10n_ae_e_invoicing_info');
        if (eInvoicingInfo) {
            const countryOption = this.addressForm.country_id;
            const selectedCountryCode = countryOption.value ? countryOption.selectedOptions[0].getAttribute('code') : '';
            eInvoicingInfo.classList.toggle('d-none', selectedCountryCode !== 'AE');
        }
        return res;
    },
});
