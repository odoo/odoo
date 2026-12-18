import { expect, test } from "@odoo/hoot";
import { setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { renderSaleDetailsReceipt, expectSaleDetailsTicket, normalizeText } from "../receipt_utils";

definePosModels();

const baseSaleDetails = {
    currency: { total_paid: 150 },
    products: [
        {
            name: "Food",
            qty: 5,
            total: 100,
            products: [
                { product_id: 1, product_name: "Burger", quantity: 3, total_paid: 60 },
                { product_id: 2, product_name: "Fries", quantity: 2, total_paid: 40 },
            ],
        },
    ],
    refund_products: [],
    cancelled_products: [],
    payments: [
        { name: "Cash", total: 100 },
        { name: "Bank", total: 50 },
    ],
    net_taxes: [{ id: 1, name: "VAT 15%", base_amount: 130.43, tax_amount: 19.57 }],
    amount_untaxed: 130.43,
    amount_tax: 19.57,
};

test("sale details ticket renders sold products by category", async () => {
    const store = await setupPosEnv();

    const { ticket } = renderSaleDetailsReceipt(store, baseSaleDetails);

    expectSaleDetailsTicket(ticket, {
        is_sold_section: true,
        sold_categories: [{ name: "Food", products: ["Burger", "Fries"] }],
        is_refund_section: false,
        is_company_info: true,
    });
});

test("sale details ticket renders refunded products", async () => {
    const store = await setupPosEnv();

    const details = {
        ...baseSaleDetails,
        refund_products: [
            {
                name: "Drinks",
                qty: 1,
                total: -10,
                products: [{ product_id: 3, product_name: "Soda", quantity: 1, total_paid: -10 }],
            },
        ],
    };

    const { ticket } = renderSaleDetailsReceipt(store, details);

    expectSaleDetailsTicket(ticket, {
        is_sold_section: true,
        is_refund_section: true,
    });
});

test("sale details ticket renders payments section", async () => {
    const store = await setupPosEnv();

    const { ticket } = renderSaleDetailsReceipt(store, baseSaleDetails);

    expectSaleDetailsTicket(ticket, {
        payments: [{ name: "Cash" }, { name: "Bank" }],
    });
});

test("sale details ticket renders taxes section", async () => {
    const store = await setupPosEnv();

    const { ticket } = renderSaleDetailsReceipt(store, baseSaleDetails);

    expectSaleDetailsTicket(ticket, {
        taxes: [{ name: "VAT 15%", base_amount: "130.43", tax_amount: "19.57" }],
        amount_untaxed: "130.43",
        amount_tax: "19.57",
    });
});

test("sale details ticket renders total paid", async () => {
    const store = await setupPosEnv();

    const { ticket } = renderSaleDetailsReceipt(store, baseSaleDetails);

    expectSaleDetailsTicket(ticket, {
        total_paid: "150.00",
    });
});

test("sale details ticket renders logo when configured", async () => {
    const store = await setupPosEnv();
    const data =
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z9DwHwAGBQKA3H7sNwAAAABJRU5ErkJggg==";
    store.config.logo = {
        content: data,
    };

    const { ticket } = renderSaleDetailsReceipt(store, baseSaleDetails);

    expectSaleDetailsTicket(ticket, {
        logo: true,
        is_sold_section: true,
        total_paid: "150.00",
    });
});

test("sale details ticket does not render logo when not configured", async () => {
    const store = await setupPosEnv();
    store.config.logo = false;

    const { ticket } = renderSaleDetailsReceipt(store, baseSaleDetails);

    expectSaleDetailsTicket(ticket, {
        logo: false,
        is_sold_section: true,
        total_paid: "150.00",
    });
});

test("sale details ticket renders no sold section when no products", async () => {
    const store = await setupPosEnv();

    const details = {
        ...baseSaleDetails,
        products: [],
    };

    const { ticket } = renderSaleDetailsReceipt(store, details);

    expectSaleDetailsTicket(ticket, {
        is_sold_section: false,
        is_refund_section: false,
        payments: [{ name: "Cash" }, { name: "Bank" }],
        total_paid: "150.00",
        is_company_info: true,
    });
});

test("sale details ticket renders multiple categories", async () => {
    const store = await setupPosEnv();

    const details = {
        currency: { total_paid: 250 },
        products: [
            {
                name: "Food",
                qty: 3,
                total: 150,
                products: [{ product_id: 1, product_name: "Burger", quantity: 3, total_paid: 150 }],
            },
            {
                name: "Drinks",
                qty: 4,
                total: 100,
                products: [
                    { product_id: 2, product_name: "Cola", quantity: 2, total_paid: 50 },
                    { product_id: 3, product_name: "Water", quantity: 2, total_paid: 50 },
                ],
            },
        ],
        refund_products: [],
        cancelled_products: [],
        payments: [{ name: "Cash", total: 250 }],
        amount_untaxed: 250,
        amount_tax: 0,
    };

    const { ticket } = renderSaleDetailsReceipt(store, details);

    expectSaleDetailsTicket(ticket, {
        is_sold_section: true,
        sold_categories: [
            { name: "Food", products: ["Burger"] },
            { name: "Drinks", products: ["Cola", "Water"] },
        ],
        total_paid: "250.00",
    });
});

test("sale details ticket hides empty presets and taxes sections", async () => {
    const store = await setupPosEnv();

    const { ticket } = renderSaleDetailsReceipt(store, {
        ...baseSaleDetails,
        products: [],
        presets: [],
        net_taxes: [],
    });

    const headers = [...ticket.querySelectorAll(".text-large.text-center.text-bold")].map((h) =>
        normalizeText(h.textContent)
    );
    expect(headers).not.toInclude("PRESETS:");
    expect(headers).not.toInclude("TAXES:");
    expect(headers).toInclude("TOTAL:");
});

test("sale details ticket renders presets section", async () => {
    const store = await setupPosEnv();

    const { ticket } = renderSaleDetailsReceipt(store, {
        ...baseSaleDetails,
        presets: [{ id: 1, name: "Dine In", order_count: 20, total: 981.3 }],
    });

    expect(normalizeText(ticket.textContent)).toInclude("PRESETS:");
    expect(normalizeText(ticket.textContent)).toInclude("Dine In (20 orders)");
});

test("sale details ticket shows the session and the date at the bottom, not on the payments", async () => {
    const store = await setupPosEnv();
    store.session.name = "Shop/00001";

    const { ticket } = renderSaleDetailsReceipt(store, {
        ...baseSaleDetails,
        payments: [{ name: "Cash Shop/00001", method_name: "Cash", total: 150 }],
    });

    const companyInfo = ticket.querySelector("tbody[name='company_info']");
    expect(normalizeText(companyInfo.querySelector("[name='session_name']").textContent)).toBe(
        "Shop/00001"
    );
    expect(normalizeText(ticket.querySelector("[name='print_date']").textContent)).not.toBe("");
    expect(normalizeText(ticket.textContent).split("Shop/00001").length).toBe(2);
});
