import { CustomerAddress } from '@portal/interactions/address';
import { patch } from '@web/core/utils/patch';

patch(CustomerAddress.prototype, {
    // /shop/address

    setup() {
        super.setup();
        // There is two main buttons in the DOM for mobile or desktop. User can switch from one mode
        // to the other by rotating their tablet.
<<<<<<< 9705f163bf39221269f8aacc42bf3ec1d6e1da74
        const submitButtons = document.getElementsByName('website_sale_main_button');
        const boundSaveAddress = this.saveAddress.bind(this);
        submitButtons.forEach(submitButton => {
            submitButton.addEventListener('click', boundSaveAddress);
            this.registerCleanup(() => submitButton.removeEventListener('click', boundSaveAddress));
        });
||||||| fbc61b875cf8c40b4858664d69c05a7ccc7ff705
        this.submitButtons = document.getElementsByName("website_sale_main_button");
        if (this.submitButtons) {
            this._boundSaveAddress = this.saveAddress.bind(this);
            this.submitButtons.forEach(
                submitButton => submitButton.addEventListener('click', this._boundSaveAddress)
            );
        }
    },

    destroy() {
        if (this.submitButtons) {
            this.submitButtons.forEach(
                submitButton => submitButton.removeEventListener('click', this._boundSaveAddress)
            );
        }
        super.destroy();
=======
        this.submitButtons = document.getElementsByName("website_sale_main_button");
        if (this.submitButtons) {
            this._boundSaveAddress = this.saveAddress.bind(this);
            this.submitButtons.forEach(
                submitButton => submitButton.addEventListener('click', this._boundSaveAddress)
            );
        }
    },

    start() {
        super.start();
        if (this.submitButtons.length) {
            this.addListener(window, 'pageshow', (ev) => ev.persisted && window.location.reload());
        }
    },

    destroy() {
        if (this.submitButtons) {
            this.submitButtons.forEach(
                submitButton => submitButton.removeEventListener('click', this._boundSaveAddress)
            );
        }
        super.destroy();
>>>>>>> 45f541002ffb5f3a31ffbcb48708e8c4db18a7ca
    },
});
