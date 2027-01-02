import { describe, expect, test } from '@odoo/hoot';
import { click } from '@odoo/hoot-dom';
import { animationFrame } from '@odoo/hoot-mock';
import { setupInteractionWhiteList, startInteractions } from '@web/../tests/public/helpers';
import { patchWithCleanup } from '@web/../tests/web_test_helpers';
import { ConnectionLostError, rpc } from '@web/core/network/rpc';

setupInteractionWhiteList(['payment.payment_form', 'payment.payment_button']);
describe.current.tags('interaction_dev');

async function payOffline(paymentOptionType) {
    patchWithCleanup(rpc, {
        _rpc(url) {
            if (url === '/payment/transaction') {
                return Promise.reject(new ConnectionLostError(url));
            }
            return super._rpc(...arguments);
        },
    });
    expect.errors(1);
    await startInteractions(`
        <form id="o_payment_form" data-transaction-route="/payment/transaction">
            <input type="radio" name="o_payment_radio" checked="checked"
                data-payment-option-type="${paymentOptionType}"/>
            <button name="o_payment_submit_button">Pay now</button>
        </form>
    `);
    await click('button[name="o_payment_submit_button"]');
    await animationFrame();
    expect.verifyErrors([/Connection to "\/payment\/transaction" couldn't be established/]);
}

test('the customer can try again when the connection is lost', async () => {
    await payOffline('payment_method');
    expect('button[name="o_payment_submit_button"]').toBeEnabled();
});

test('the button stays disabled with a token, as it may have been charged', async () => {
    await payOffline('token');
    expect('button[name="o_payment_submit_button"]').not.toBeEnabled();
});
