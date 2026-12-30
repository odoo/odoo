import { describe, expect, test } from '@odoo/hoot';
import { setupInteractionWhiteList, startInteractions } from '@web/../tests/public/helpers';
import { browser } from '@web/core/browser/browser';

setupInteractionWhiteList('payment.payment_form');
describe.current.tags('interaction_dev');

test('reload the page when it is restored from the bfcache', async () => {
    browser.location.addEventListener('reload', () => expect.step('reload'));
    await startInteractions('<form id="o_payment_form"/>');

    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: false }));
    expect.verifySteps([]);
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }));
    expect.verifySteps(['reload']);
});
