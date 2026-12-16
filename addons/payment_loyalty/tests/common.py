# Part of Odoo. See LICENSE file for full copyright and licensing details.


def publish_loyalty_provider(env, code, company):
    """Publish and return the loyalty card provider of the company.

    The provider of the data file belongs to a single company, which isn't always the company of
    the tests (e.g., with all modules installed). Every other company has its own copy, and moving
    the provider of the data file to another company would leave its payment method line on the
    journal of its former company.

    :param odoo.api.Environment env: The environment of the returned provider.
    :param str code: The code of the provider, `gift_card` or `ewallet`.
    :param res.company company: The company of the provider.
    :return: The published provider.
    :rtype: payment.provider
    """
    provider = (
        env["payment.provider"]
        .sudo()
        .search([("code", "=", code), ("company_id", "=", company.id)], limit=1)
    )
    provider.is_published = True
    return provider.with_env(env)
