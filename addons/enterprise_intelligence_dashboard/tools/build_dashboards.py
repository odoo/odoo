#!/usr/bin/env python3
"""Generate native Odoo 19 Spreadsheet workbooks, without cached business data.

Source schema is the installed spreadsheet_dashboard_account/stock_account JSON.
Run from any directory; output is deterministic. Company scoping is applied by
the server when serializing these dashboards, rather than a removable UI filter.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reference_layout import apply_reference_layout

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "files"
NAVY = "#071426"
GOLD = "#D4A843"
BLUE = "#2457A7"
GRAY = "#64748B"
WHITE = "#FFFFFF"
BG = "#F3F5F8"

POSTED = [["parent_state", "=", "posted"]]
SALES = POSTED + [["move_id.move_type", "in", ["out_invoice", "out_refund"]], ["display_type", "=", "product"]]
AR = POSTED + [["account_id.account_type", "=", "asset_receivable"], ["amount_residual", "!=", 0]]
OVERDUE = AR + [["date_maturity", "<", "__EID_TODAY__"], ["amount_residual", ">", 0]]
RECEIPTS = POSTED + [["account_id.account_type", "=", "asset_cash"], ["debit", ">", 0], ["payment_id", "!=", False], ["payment_id.payment_type", "=", "inbound"], ["payment_id.partner_type", "=", "customer"], ["payment_id.paired_internal_transfer_payment_id", "=", False]]
QUANTS = [["location_id.usage", "=", "internal"], ["owner_id", "=", False]]
OPEN_PICKINGS = [["state", "in", ["waiting", "confirmed", "assigned"]]]
REORDER = [["active", "=", True]]
PO = [["state", "=", "purchase"]]


def tr(en, ar):
    return (en, ar)


def source(key, model, domain, measures, rows=(), date=None, relations=None, action=None, sort=None):
    return dict(key=key, model=model, domain=domain, measures=measures, rows=list(rows), date=date, relations=relations or {}, action=action, sort=sort)


def metric(name, source_key, measure="__count", sign=1, definition=None, direction="context", unit="count"):
    return dict(name=name, source=source_key, measure=measure, sign=sign, definition=definition, direction=direction, unit=unit)


def chart(name, source_key, group, measure="__count", kind="bar"):
    return dict(name=name, source=source_key, group=list(group), measure=measure, kind=kind)


def definitions():
    aml_rel = {"partner": "partner_id", "product": "product_id", "category": "product_id.categ_id"}
    quant_rel = {"warehouse": "warehouse_id", "location": "location_id", "product": "product_id", "category": "product_categ_id"}
    picking_rel = {"warehouse": "picking_type_id.warehouse_id", "partner": "partner_id"}
    money_note = tr("Amounts use the active company's currency. Company changes reload the dashboard. Period filters affect flows only; receivables and stock are current balances.", "المبالغ بعملة الشركة الحالية. تغيير الشركة يعيد تحميل اللوحة. فلتر الفترة للتدفقات فقط؛ الذمم والمخزون أرصدة حالية.")
    sales_note = tr("Net invoiced sales = minus posted customer invoice/refund product-line balance; taxes excluded. This is invoiced revenue, not confirmed sales orders. Native drill-through retains the source domain.", "صافي المبيعات المفوترة = سالب رصيد بنود المنتجات في فواتير العملاء والإشعارات الدائنة المعتمدة، دون الضرائب. يختلف عن أوامر البيع المؤكدة.")
    cash_note = tr("Liquidity receipts are posted customer-payment debits to cash/bank asset accounts, excluding paired internal transfers. They do not certify bank settlement or invoice allocation. Outstanding receipt accounts are excluded.", "مقبوضات السيولة هي مدين حسابات النقدية والمصرف لدفعات العملاء المرحلة، مع استبعاد التحويلات الداخلية المقترنة. لا تثبت التسوية المصرفية أو تخصيص الفواتير؛ تستبعد حسابات المقبوضات المعلقة.")
    stock_note = tr("Current internal stock with no third-party owner. Values use native Odoo 19 stock.quant.value; no stock.valuation.layer assumption. Quantity rows stay separated by product and unit, with grand totals disabled.", "المخزون الداخلي الحالي دون ملكية طرف ثالث. القيمة من stock.quant.value الأصلي في Odoo 19. تعرض الكميات لكل صنف ووحدة دون جمع إجمالي لوحدات مختلفة.")
    ware_note = tr("Operational counts are transfers, not sales orders. Open/late/backorder cards are current queues; completed-operation trends use completion date. Capacity, picking accuracy and OTIF need approved measurement data.", "الأعداد لعمليات التحويل وليست أوامر البيع. المفتوح والمتأخر والمؤجل قوائم حالية؛ اتجاه المنفذ حسب تاريخ التنفيذ. السعة ودقة الالتقاط وOTIF تحتاج بيانات قياس معتمدة.")
    proc_note = tr("Purchase value is native purchase.report untaxed_total converted by Odoo's currency table for the current company. It is ordered value, not supplier invoices or cash paid. Supplier OTIF/quality are not inferred.", "قيمة الشراء من untaxed_total في purchase.report بتحويل العملة الأصلي للشركة الحالية. تمثل الطلبات المؤكدة وليست فواتير الموردين أو المدفوعات. لا يستنتج OTIF أو الجودة دون قياس.")
    profit_note = tr("Ledger gross result = minus income-account balance minus direct-cost expense balance. Margin denominator is ledger income. Timing, account mapping and closing entries affect the result; no product-level realized profit or contribution allocation is claimed.", "النتيجة الإجمالية الدفترية = سالب رصيد حسابات الدخل ناقص رصيد المصروفات المباشرة. المقام هو الدخل الدفتري. تتأثر بالتوقيت وتصنيف الحسابات وقيود الإقفال؛ لا تمثل ربحية صنف محققة أو تخصيص تكاليف مساهمة.")

    common_sales = source("sales", "account.move.line", SALES, ["balance", "__count"], ["partner_id"], "date", aml_rel, None, ("balance", "asc"))
    common_receipts = source("receipts", "account.move.line", RECEIPTS, ["debit", "__count"], ["partner_id"], "date", {"partner": "partner_id"}, None, ("debit", "desc"))
    common_ar = source("ar", "account.move.line", AR, ["amount_residual", "__count"], ["partner_id"], relations={"partner": "partner_id"}, sort=("amount_residual", "desc"))
    common_overdue = source("overdue", "account.move.line", OVERDUE, ["amount_residual", "__count"], ["partner_id"], relations={"partner": "partner_id"}, sort=("amount_residual", "desc"))
    common_stock = source("stock", "stock.quant", QUANTS, ["value", "quantity", "reserved_quantity", "available_quantity", "__count"], ["product_id", "product_uom_id"], relations=quant_rel, action="stock.dashboard_open_quants", sort=("value", "desc"))
    common_late = source("late", "stock.picking", OPEN_PICKINGS + [["scheduled_date", "<", "__EID_TODAY__"]], ["__count"], ["picking_type_id"], relations=picking_rel)
    common_open = source("open", "stock.picking", OPEN_PICKINGS, ["__count"], ["picking_type_id"], relations=picking_rel)
    common_done = source("done", "stock.picking", [["state", "=", "done"]], ["__count"], ["picking_type_id"], "date_done", picking_rel)
    common_po = source("po", "purchase.report", PO, ["untaxed_total", "__count"], ["partner_id"], "date_order", {"partner": "partner_id", "product": "product_id", "category": "category_id"}, sort=("untaxed_total", "desc"))
    income = source("income", "account.move.line", POSTED + [["account_id.account_type", "=", "income"]], ["balance", "__count"], ["account_id"], "date", sort=("balance", "asc"))
    costs = source("costs", "account.move.line", POSTED + [["account_id.account_type", "=", "expense_direct_cost"]], ["balance", "__count"], ["account_id"], "date", sort=("balance", "desc"))

    return {
        "executive": dict(title=tr("Executive Command Center", "مركز القيادة التنفيذي"), subtitle=tr("SALES · LIQUIDITY · RECEIVABLES · STOCK", "المبيعات · السيولة · الذمم · المخزون"), sources=[common_sales, common_receipts, common_ar, common_overdue, common_stock, common_late, common_open, common_done], metrics=[
            metric(tr("Net invoiced sales", "صافي المبيعات المفوترة"), "sales", "balance", -1, sales_note, "higher", "currency"),
            metric(tr("Posted liquidity receipts", "مقبوضات السيولة المرحلة"), "receipts", "debit", definition=cash_note, direction="higher", unit="currency"),
            metric(tr("Current net receivables", "صافي الذمم الحالية"), "ar", "amount_residual", definition=money_note, direction="lower", unit="currency"),
            metric(tr("Overdue debit receivables", "الذمم المدينة المتأخرة"), "overdue", "amount_residual", definition=money_note, direction="lower", unit="currency"),
            metric(tr("Current owned stock value", "قيمة المخزون المملوك"), "stock", "value", definition=stock_note, unit="currency"),
            metric(tr("Late open transfers", "عمليات مفتوحة متأخرة"), "late", definition=ware_note, direction="lower"),
            metric(tr("Open transfers", "العمليات المفتوحة"), "open", definition=ware_note),
            metric(tr("Completed transfers", "العمليات المنفذة"), "done", definition=ware_note, direction="higher"),
        ], charts=[chart(tr("Invoiced line balance by month", "رصيد بنود المبيعات حسب الشهر"), "sales", ["date:month"], "balance", "line"), chart(tr("Liquidity receipts by month", "مقبوضات السيولة حسب الشهر"), "receipts", ["date:month"], "debit", "line"), chart(tr("Stock value by category", "قيمة المخزون حسب الفئة"), "stock", ["product_categ_id"], "value", "pie"), chart(tr("Warehouse operations by type", "عمليات المستودعات حسب النوع"), "open", ["picking_type_id"])], tables=[("sales", tr("Customers · signed ledger balances", "العملاء · الأرصدة الدفترية بإشارتها"), ["balance", "__count"]), ("overdue", tr("Current overdue exposure", "التعرض الحالي للذمم المتأخرة"), ["amount_residual", "__count"])], notes=[money_note, sales_note, cash_note, stock_note]),

        "sales": dict(title=tr("Sales Intelligence", "ذكاء المبيعات"), subtitle=tr("CONFIRMED ORDERS · CUSTOMERS · PRODUCTS", "الأوامر المؤكدة · العملاء · المنتجات"), sources=[
            source("sales", "sale.report", [["state", "=", "sale"]], ["price_subtotal", "discount_amount", "__count"], ["partner_id"], "date", {"partner":"partner_id", "product":"product_id", "category":"categ_id"}, sort=("price_subtotal", "desc")),
            source("orders", "sale.order", [["state", "=", "sale"]], ["__count"], ["team_id"], "date_order", {"partner":"partner_id"}),
            source("quotes", "sale.order", [["state", "in", ["draft", "sent"]]], ["__count"], ["team_id"], "date_order", {"partner":"partner_id"}),
            source("sales_products", "sale.report", [["state", "=", "sale"]], ["price_subtotal", "discount_amount", "__count"], ["product_id"], "date", {"partner":"partner_id", "product":"product_id", "category":"categ_id"}, sort=("price_subtotal", "desc")),
            source("to_invoice", "sale.order", [["state", "=", "sale"], ["invoice_status", "=", "to invoice"]], ["__count"], ["user_id"], "date_order", {"partner":"partner_id"}),
        ], metrics=[metric(tr("Confirmed order untaxed value", "قيمة الأوامر المؤكدة دون ضريبة"), "sales", "price_subtotal", definition=tr("Native sale.report price_subtotal, confirmed orders only, converted by native currency table for the active company. This is not posted invoice revenue.", "قيمة price_subtotal في sale.report للأوامر المؤكدة بتحويل العملة الأصلي للشركة الحالية. لا تمثل إيراد الفواتير المرحلة."), direction="higher", unit="currency"), metric(tr("Confirmed-order discounts", "خصومات الأوامر المؤكدة"), "sales", "discount_amount", direction="lower", unit="currency"), metric(tr("Confirmed sales orders", "أوامر البيع المؤكدة"), "orders", direction="higher"), metric(tr("Open quotations", "عروض الأسعار المفتوحة"), "quotes"), metric(tr("Orders awaiting invoicing", "أوامر تنتظر الفوترة"), "to_invoice"), metric(tr("Native sales analysis rows", "سجلات تحليل المبيعات الأصلية"), "sales")], charts=[chart(tr("Confirmed order value trend", "اتجاه قيمة الأوامر المؤكدة"), "sales", ["date:month"], "price_subtotal", "line"), chart(tr("Confirmed orders by team", "الأوامر المؤكدة حسب الفريق"), "orders", ["team_id"]), chart(tr("Confirmed value by product", "القيمة المؤكدة حسب الصنف"), "sales_products", ["product_id"], "price_subtotal"), chart(tr("Orders awaiting invoicing by salesperson", "أوامر تنتظر الفوترة حسب المندوب"), "to_invoice", ["user_id"])], tables=[("sales", tr("Confirmed value by customer", "القيمة المؤكدة حسب العميل"), ["price_subtotal", "__count"]), ("sales_products", tr("Confirmed value by product", "القيمة المؤكدة حسب الصنف"), ["price_subtotal", "__count"])], notes=[money_note, tr("This sales-role workbook reads native Sales models only. Confirmed order value and discounts are commercial commitments, not net invoiced sales. Executive invoicing metrics require accounting access.", "تقرأ لوحة دور المبيعات نماذج المبيعات الأصلية فقط. قيمة الأوامر والخصومات التزامات تجارية وليست صافي مبيعات مفوترة؛ مؤشرات الفوترة التنفيذية تتطلب صلاحيات المحاسبة.")]),

        "collections": dict(title=tr("Collections & Receivables", "التحصيل والذمم المدينة"), subtitle=tr("CURRENT EXPOSURE · POSTED LIQUIDITY", "التعرض الحالي · السيولة المرحلة"), sources=[common_receipts, common_ar, common_overdue,
            source("due_today", "account.move.line", AR + [["date_maturity", "=", "__EID_TODAY__"], ["amount_residual", ">", 0]], ["amount_residual", "__count"], ["partner_id"], relations={"partner":"partner_id"}),
            source("not_due", "account.move.line", AR + [["date_maturity", ">", "__EID_TODAY__"], ["amount_residual", ">", 0]], ["amount_residual", "__count"], ["partner_id"], relations={"partner":"partner_id"}),
            source("ar_credit", "account.move.line", AR + [["amount_residual", "<", 0]], ["amount_residual", "__count"], ["partner_id"], relations={"partner":"partner_id"}),
        ], metrics=[metric(tr("Posted liquidity receipts", "مقبوضات السيولة المرحلة"), "receipts", "debit", definition=cash_note, direction="higher", unit="currency"), metric(tr("Current net receivables", "صافي الذمم الحالية"), "ar", "amount_residual", definition=money_note, direction="lower", unit="currency"), metric(tr("Overdue debit receivables", "الذمم المدينة المتأخرة"), "overdue", "amount_residual", direction="lower", unit="currency"), metric(tr("Due today", "مستحق اليوم"), "due_today", "amount_residual", unit="currency"), metric(tr("Not-yet-due debit balances", "أرصدة مدينة غير مستحقة"), "not_due", "amount_residual", unit="currency"), metric(tr("Open receivable credits", "أرصدة دائنة مفتوحة بالذمم"), "ar_credit", "amount_residual", unit="currency")], charts=[chart(tr("Liquidity receipts trend", "اتجاه مقبوضات السيولة"), "receipts", ["date:month"], "debit", "line"), chart(tr("Receipts by journal", "المقبوضات حسب اليومية"), "receipts", ["journal_id"], "debit", "pie"), chart(tr("Current overdue by customer", "المتأخر الحالي حسب العميل"), "overdue", ["partner_id"], "amount_residual"), chart(tr("Receivables by maturity month", "الذمم حسب شهر الاستحقاق"), "ar", ["date_maturity:month"], "amount_residual")], tables=[("overdue", tr("Overdue customers", "العملاء ذوو الذمم المتأخرة"), ["amount_residual", "__count"]), ("receipts", tr("Posted customer liquidity", "سيولة العملاء المرحلة"), ["debit", "__count"])], notes=[money_note, cash_note, tr("Receivables use current installment residuals; historical as-of receivables, DSO and CEI require a separate approved historical computation.", "الذمم من متبقي الاستحقاقات الحالي؛ الرصيد التاريخي وDSO وCEI تتطلب احتساباً تاريخياً معتمداً مستقلاً.")]),

        "inventory": dict(title=tr("Inventory Intelligence", "ذكاء المخزون"), subtitle=tr("OWNED STOCK · VALUE · RESERVATIONS", "المخزون المملوك · القيمة · الحجوزات"), sources=[common_stock,
            source("negative", "stock.quant", QUANTS + [["quantity", "<", 0]], ["__count", "value", "quantity"], ["product_id", "product_uom_id"], relations=quant_rel),
            source("reserved", "stock.quant", QUANTS + [["reserved_quantity", ">", 0]], ["__count"], ["product_id", "product_uom_id"], relations=quant_rel),
            source("locations", "stock.quant", QUANTS, ["value", "__count"], ["location_id"], relations=quant_rel, sort=("value", "desc")),
            source("rules", "stock.warehouse.orderpoint", REORDER, ["__count"], ["warehouse_id"], relations={"warehouse":"warehouse_id", "location":"location_id", "product":"product_id", "category":"product_id.categ_id"}),
            source("external", "stock.quant", [["location_id.usage", "=", "internal"], ["owner_id", "!=", False]], ["__count"], ["owner_id"], relations=quant_rel),
        ], metrics=[metric(tr("Current owned stock value", "قيمة المخزون المملوك"), "stock", "value", definition=stock_note, unit="currency"), metric(tr("Current quant records", "سجلات أرصدة المخزون"), "stock"), metric(tr("Negative quant records", "سجلات رصيد سالب"), "negative", direction="lower"), metric(tr("Quant records with reservations", "سجلات لها حجوزات"), "reserved"), metric(tr("Active replenishment rules", "قواعد إعادة التوريد النشطة"), "rules"), metric(tr("Third-party owner quant records", "سجلات ملكية الأطراف الأخرى"), "external")], charts=[chart(tr("Owned value by category", "القيمة المملوكة حسب الفئة"), "stock", ["product_categ_id"], "value", "pie"), chart(tr("Owned value by warehouse", "القيمة المملوكة حسب المستودع"), "stock", ["warehouse_id"], "value"), chart(tr("Value by product", "القيمة حسب الصنف"), "stock", ["product_id"], "value"), chart(tr("Negative quant records by location", "سجلات الرصيد السالب حسب الموقع"), "negative", ["location_id"])], tables=[("stock", tr("Stock position by product and UOM", "الرصيد حسب الصنف ووحدة القياس"), ["quantity", "reserved_quantity", "available_quantity", "value"]), ("locations", tr("Owned value by location", "القيمة المملوكة حسب الموقع"), ["value", "__count"])], notes=[stock_note, tr("No historical valuation, FIFO remaining-layer age, FSN/ABC classification or available/reserved stock value is estimated by this workbook.", "لا يقدّر هذا المصنف التقييم التاريخي أو عمر الكميات المتبقية أو تصنيفات FSN/ABC أو قيمة المخزون المتاح والمحجوز.")]),

        "warehouse": dict(title=tr("Warehouse & Replenishment", "المستودعات وإعادة التوريد"), subtitle=tr("OPERATIONS · DELAYS · NATIVE ORDERPOINTS", "العمليات · التأخير · قواعد الطلب الأصلية"), sources=[common_open, common_late, common_done,
            source("incoming", "stock.picking", OPEN_PICKINGS + [["picking_type_code", "=", "incoming"]], ["__count"], ["picking_type_id"], relations=picking_rel),
            source("outgoing", "stock.picking", OPEN_PICKINGS + [["picking_type_code", "=", "outgoing"]], ["__count"], ["picking_type_id"], relations=picking_rel),
            source("backorders", "stock.picking", OPEN_PICKINGS + [["backorder_id", "!=", False]], ["__count"], ["picking_type_id"], relations=picking_rel),
            source("rules", "stock.warehouse.orderpoint", REORDER, ["__count"], ["warehouse_id"], relations={"warehouse":"warehouse_id", "product":"product_id"}),
        ], metrics=[metric(tr("Open operations", "العمليات المفتوحة"), "open", definition=ware_note), metric(tr("Late open operations", "العمليات المفتوحة المتأخرة"), "late", direction="lower"), metric(tr("Completed operations", "العمليات المنفذة"), "done", direction="higher"), metric(tr("Open receipts", "الاستلامات المفتوحة"), "incoming"), metric(tr("Open deliveries", "التسليمات المفتوحة"), "outgoing"), metric(tr("Open backorders", "الطلبات المؤجلة المفتوحة"), "backorders", direction="lower"), metric(tr("Active native orderpoints", "قواعد إعادة الطلب النشطة"), "rules")], charts=[chart(tr("Completed operations trend", "اتجاه العمليات المنفذة"), "done", ["date_done:month"], kind="line"), chart(tr("Current queue by operation type", "العمل الحالي حسب نوع العملية"), "open", ["picking_type_id"], kind="pie"), chart(tr("Late operations by warehouse", "العمليات المتأخرة حسب المستودع"), "late", ["picking_type_id"]), chart(tr("Replenishment rules by warehouse", "قواعد التوريد حسب المستودع"), "rules", ["warehouse_id"])], tables=[("open", tr("Current operations queue", "قائمة العمليات الحالية"), ["__count"]), ("late", tr("Current late operations", "العمليات المتأخرة الحالية"), ["__count"])], notes=[ware_note, tr("Replenishment remains Odoo's native workflow. This dashboard creates no purchase orders or transfers. Rule records can be inspected through the native source.", "تظل إعادة التوريد عبر إجراءات Odoo الأصلية. لا تنشئ اللوحة أوامر شراء أو تحويلات؛ يمكن فحص قواعد الطلب من المصدر الأصلي.")]),

        "procurement": dict(title=tr("Procurement & Suppliers", "المشتريات والموردون"), subtitle=tr("ORDERED VALUE · RFQS · SUPPLIERS", "قيمة الطلبات · العروض · الموردون"), sources=[common_po,
            source("po_count", "purchase.order", PO, ["__count"], ["partner_id"], "date_order", {"partner":"partner_id"}),
            source("rfq", "purchase.order", [["state", "in", ["draft", "sent", "to approve"]]], ["__count"], ["partner_id"], "date_order", {"partner":"partner_id"}),
            source("uninvoiced", "purchase.order", PO + [["invoice_status", "=", "to invoice"]], ["__count"], ["partner_id"], "date_order", {"partner":"partner_id"}),
            source("po_products", "purchase.report", PO, ["untaxed_total", "qty_ordered", "qty_received", "qty_billed"], ["product_id", "product_uom_id"], "date_order", {"partner":"partner_id", "product":"product_id", "category":"category_id"}, sort=("untaxed_total", "desc")),
        ], metrics=[metric(tr("Confirmed untaxed purchase value", "قيمة المشتريات المؤكدة دون ضريبة"), "po", "untaxed_total", definition=proc_note, unit="currency"), metric(tr("Confirmed purchase orders", "أوامر الشراء المؤكدة"), "po_count"), metric(tr("Open RFQs / approvals", "عروض الشراء والاعتمادات المفتوحة"), "rfq"), metric(tr("Orders awaiting invoicing", "أوامر تنتظر الفوترة"), "uninvoiced"), metric(tr("Native purchase analysis rows", "سجلات تحليل المشتريات الأصلية"), "po")], charts=[chart(tr("Confirmed purchase value trend", "اتجاه قيمة المشتريات المؤكدة"), "po", ["date_order:month"], "untaxed_total", "line"), chart(tr("Confirmed value by supplier", "القيمة المؤكدة حسب المورد"), "po", ["partner_id"], "untaxed_total"), chart(tr("Purchase value by category", "قيمة المشتريات حسب الفئة"), "po", ["category_id"], "untaxed_total", "pie"), chart(tr("Purchase orders by buyer", "أوامر الشراء حسب المشتري"), "po_count", ["user_id"])], tables=[("po", tr("Supplier purchase analysis", "تحليل المشتريات حسب المورد"), ["untaxed_total", "__count"]), ("po_products", tr("Ordered / received / billed by product and UOM", "المطلوب والمستلم والمفوتر حسب الصنف والوحدة"), ["qty_ordered", "qty_received", "qty_billed", "untaxed_total"])], notes=[money_note, proc_note]),

        "profitability": dict(title=tr("Ledger Profitability", "الربحية الدفترية"), subtitle=tr("INCOME · DIRECT COST · GROSS RESULT", "الدخل · التكلفة المباشرة · النتيجة الإجمالية"), sources=[income, costs,
            source("expenses", "account.move.line", POSTED + [["account_id.account_type", "=", "expense"]], ["balance", "__count"], ["account_id"], "date", sort=("balance", "desc")),
        ], metrics=[metric(tr("Posted ledger income", "الدخل الدفتري المرحل"), "income", "balance", -1, profit_note, "higher", "currency"), metric(tr("Posted direct costs", "التكاليف المباشرة المرحلة"), "costs", "balance", definition=profit_note, direction="lower", unit="currency"), dict(name=tr("Ledger gross result", "النتيجة الإجمالية الدفترية"), expression="B2-B3", definition=profit_note, direction="higher", unit="currency"), dict(name=tr("Ledger gross margin", "الهامش الإجمالي الدفتري"), expression='IF(B2=0,"N/A",(B2-B3)/B2)', definition=profit_note, direction="higher", unit="percent"), metric(tr("Posted operating expense", "المصروفات التشغيلية المرحلة"), "expenses", "balance", definition=profit_note, direction="lower", unit="currency")], charts=[chart(tr("Signed income balance trend", "اتجاه رصيد الدخل بإشارته"), "income", ["date:month"], "balance", "line"), chart(tr("Direct-cost trend", "اتجاه التكاليف المباشرة"), "costs", ["date:month"], "balance", "line"), chart(tr("Direct costs by account", "التكاليف المباشرة حسب الحساب"), "costs", ["account_id"], "balance"), chart(tr("Operating expense by account", "المصروفات التشغيلية حسب الحساب"), "expenses", ["account_id"], "balance")], tables=[("income", tr("Income account balances", "أرصدة حسابات الدخل"), ["balance", "__count"]), ("costs", tr("Direct-cost account balances", "أرصدة حسابات التكلفة المباشرة"), ["balance", "__count"])], notes=[money_note, profit_note]),
    }


FILTER_LABELS = {
    "period": ("Flow period", "فترة التدفقات"), "partner": ("Customer / supplier", "العميل / المورد"),
    "product": ("Product", "الصنف"), "category": ("Product category", "فئة الصنف"),
    "warehouse": ("Warehouse", "المستودع"), "location": ("Stock location", "الموقع التخزيني"),
}
FILTER_MODELS = {"partner":"res.partner", "product":"product.product", "category":"product.category", "warehouse":"stock.warehouse", "location":"stock.location"}


def build(key, spec, lang):
    ar = lang == "ar"
    text = lambda pair: pair[1 if ar else 0] if isinstance(pair, tuple) else pair
    uid = lambda suffix: str(uuid5(NAMESPACE_URL, f"enterprise_intelligence_dashboard/{key}/{lang}/{suffix}"))
    sources = {s["key"]: copy.deepcopy(s) for s in spec["sources"]}
    active_filters = set()
    for s in sources.values():
        active_filters.update(s["relations"])
        if s["date"]:
            active_filters.add("period")
    filters = []
    for f in ["period", "warehouse", "location", "partner", "category", "product"]:
        if f not in active_filters:
            continue
        if f == "period":
            filters.append(dict(id=f, type="date", label=text(FILTER_LABELS[f]), defaultValue="last_90_days"))
        else:
            filters.append(dict(id=f, type="relation", label=text(FILTER_LABELS[f]), modelName=FILTER_MODELS[f], defaultValueDisplayNames=[], includeChildren=(f == "category")))
    def matching(s):
        result = {f:dict(chain=chain, type="many2one") for f, chain in s["relations"].items()}
        if s["date"]:
            result["period"] = dict(chain=s["date"], type="datetime" if s["date"] in ["date_done", "date_order"] or (s["date"] == "date" and s["model"] == "sale.report") else "date", offset=0)
        return result
    pivots = {}
    for n, s in enumerate(sources.values(), 1):
        s["formulaId"] = str(n)
        measures = [dict(id=m, fieldName=m, **({"aggregator":"sum"} if m != "__count" else {})) for m in s["measures"]]
        p = dict(type="ODOO", model=s["model"], domain=s["domain"], context={}, rows=[dict(fieldName=f) for f in s["rows"]], columns=[], measures=measures, name=text(spec["title"])+" · "+s["key"], formulaId=str(n), fieldMatching=matching(s))
        if s["action"]:
            p["actionXmlId"] = s["action"]
        if s["sort"]:
            p["sortedColumn"] = dict(measure=s["sort"][0], order=s["sort"][1], domain=[])
        pivots[uid("pivot/"+s["key"])] = p
    align = "right" if ar else "left"
    styles = {
        "1": dict(fillColor=NAVY,textColor=GOLD,bold=True,fontSize=22,align=align,verticalAlign="middle"),
        "2": dict(fillColor=NAVY,textColor="#F1D58A",fontSize=11,align=align,verticalAlign="middle"),
        "3": dict(fillColor=BG,textColor="#142033",fontSize=11,align=align,verticalAlign="middle"),
        "4": dict(fillColor=WHITE,textColor=NAVY,bold=True,fontSize=15,align=align,verticalAlign="middle"),
        "5": dict(fillColor=BLUE,textColor=WHITE,bold=True,fontSize=11,align=align),
        "6": dict(fillColor="#F8FAFC",textColor=GRAY,fontSize=10,align=align,wrapping="wrap"),
        "7": dict(fillColor=WHITE,textColor="#142033",fontSize=11,align=align,verticalAlign="middle"),
        "8": dict(fillColor="#FFF7E1",textColor="#8A6419",fontSize=10,align=align,wrapping="wrap"),
    }
    def sheet(name, sid, rows=90, columns=12):
        return dict(id=sid,name=name,colNumber=columns,rowNumber=rows, rows={},cols={str(i):dict(size=100 if i else 160) for i in range(columns)},merges=[],cells={},styles={},formats={},borders={},conditionalFormats=[],dataValidationRules=[],figures=[],tables=[],areGridLinesVisible=False,isVisible=True,headerGroups={"ROW":[],"COL":[]},comments={})
    dashboard = sheet(text(spec["title"]), "dashboard", 120)
    dashboard["cols"] = {str(i):dict(size=100) for i in range(12)}
    for i in range(120):
        dashboard["rows"][str(i)] = dict(size=24)
    dashboard["styles"]["A1:L120"] = 3
    dashboard["cells"]["A1"] = text(spec["title"])
    dashboard["cells"]["A3"] = text(spec["subtitle"])
    dashboard["merges"] += ["A1:L2", "A3:L3"]
    dashboard["styles"].update({"A1:L2":1,"A3:L3":2})
    dashboard["cells"]["A4"] = text(tr("LIVE ODOO SOURCES  |  CURRENT COMPANY  |  SELECTIVE FILTER MAPPINGS", "مصادر Odoo مباشرة | الشركة الحالية | فلاتر حسب مصدر البيانات"))
    dashboard["merges"].append("A4:L4")
    dashboard["cells"]["A5"] = "__EID_COMPANY__"
    dashboard["cells"]["G5"] = "__EID_CURRENCY__"
    dashboard["merges"] += ["A5:F5", "G5:L5"]
    dashboard["styles"]["A5:L5"] = 6
    dashboard["styles"]["A4:L4"] = 8
    data = sheet("Data", "data", 80, 8)
    data["cells"].update({"A1":text(tr("KPI", "المؤشر")),"B1":text(tr("Current value", "القيمة الحالية")),"C1":text(tr("Unit", "الوحدة")),"D1":text(tr("Source model", "نموذج المصدر"))})
    data["styles"]["A1:H1"] = 5
    dictionary = sheet(text(tr("Methodology", "المنهجية")), "methodology", 90, 8)
    dictionary["cols"] = {"0":dict(size=280),"1":dict(size=600),"2":dict(size=180),"3":dict(size=180),"4":dict(size=160),"5":dict(size=160),"6":dict(size=100),"7":dict(size=100)}
    dictionary["cells"].update({"A1":text(tr("KPI dictionary / audit trail", "قاموس المؤشرات / مسار التحقق")),"A3":text(tr("KPI", "المؤشر")),"B3":text(tr("Definition and source policy", "التعريف وسياسة المصدر")),"C3":text(tr("Source grain", "مستوى السجل")),"D3":text(tr("Direction", "اتجاه التحسن")),"E3":text(tr("Formula", "المعادلة"))})
    dictionary["merges"].append("A1:F1")
    dictionary["styles"].update({"A1:F1":1,"A3:F3":5,"A4:F50":6})
    for idx, m in enumerate(spec["metrics"]):
        r = idx + 2
        if "expression" in m:
            formula = "="+m["expression"]
            model = "account.move.line"
        else:
            s = sources[m["source"]]
            formula = f'=PIVOT.VALUE({s["formulaId"]},"{m["measure"]}")+0'
            if m["sign"] == -1:
                formula = "=-"+formula[1:]
            model = s["model"]
        data["cells"].update({f"A{r}":text(m["name"]),f"B{r}":formula,f"C{r}":m["unit"],f"D{r}":model})
        data["formats"][f"B{r}"] = 2 if m["unit"] == "percent" else (1 if m["unit"] == "currency" else 3)
        rr = idx+4
        dictionary["cells"].update({f"A{rr}":text(m["name"]),f"B{rr}":text(m.get("definition") or spec["notes"][0]),f"C{rr}":model,f"D{rr}":m["direction"],f"E{rr}":"'"+formula})
        dictionary["rows"][str(rr-1)] = dict(size=74)
        fid = uid("metric/"+str(idx))
        # A native scorecard remains a functional chart, not a raster card.
        col = (3-(idx%4))*3 if ar else (idx%4)*3
        row = 5+(idx//4)*6
        dashboard["figures"].append(dict(id=fid,width=284,height=126,tag="chart",data=dict(type="scorecard",title=dict(text=text(m["name"]),align=align,bold=True,color=NAVY),background=WHITE,keyValue=f"Data!B{r}",humanize=False,chartId=fid,baselineMode="text",baselineColorDown="#16865B" if m["direction"]=="lower" else "#D64545",baselineColorUp="#D64545" if m["direction"]=="lower" else "#16865B"),offset=dict(x=8,y=6),col=col,row=row))
    scorecard_pivots = {}
    for idx, m in enumerate(spec["metrics"]):
        source_key = m.get("source", "income")
        scorecard_pivots[uid("metric/"+str(idx))] = uid("pivot/"+source_key)
    chart_start = 19
    for idx, c in enumerate(spec["charts"]):
        s = sources[c["source"]]
        fid = uid("chart/"+str(idx))
        d = dict(title=dict(text=text(c["name"]),color=NAVY,bold=True,align=align),background=WHITE,legendPosition="bottom" if c["kind"]=="pie" else "none",metaData=dict(groupBy=c["group"],measure=c["measure"],order=None,resModel=s["model"],mode=c["kind"]),searchParams=dict(comparison=None,context={},domain=s["domain"],groupBy=c["group"],orderBy=[]),type="odoo_"+c["kind"],dataSets=[{}],verticalAxisPosition="left",stacked=False,chartId=fid,fieldMatching=matching(s))
        if c["kind"] == "line":
            d.update(fillArea=True,cumulatedStart=False)
        col = (1-idx%2)*6 if ar else (idx%2)*6
        dashboard["figures"].append(dict(id=fid,width=584,height=294,tag="chart",data=d,offset=dict(x=8,y=6),col=col,row=chart_start+(idx//2)*13))
    table_row = 48
    for idx, (sk, label, measures) in enumerate(spec["tables"]):
        s = sources[sk]
        # Only requested measures enter operational tables. This also keeps
        # quantities grouped by both product and UOM, without grand totals.
        table_pivot = copy.deepcopy(next(p for p in pivots.values() if p["formulaId"] == s["formulaId"]))
        new_id = str(len(pivots)+1)
        table_pivot["formulaId"] = new_id
        table_pivot["measures"] = [m for m in table_pivot["measures"] if m["id"] in measures]
        if table_pivot.get("sortedColumn",{}).get("measure") not in measures:
            table_pivot.pop("sortedColumn",None)
        pivots[uid("table-pivot/"+str(idx))] = table_pivot
        r = table_row + idx*18
        dashboard["cells"][f"A{r}"] = text(label)
        dashboard["merges"].append(f"A{r}:L{r}")
        dashboard["styles"][f"A{r}:L{r}"] = 4
        dashboard["cells"][f"A{r+2}"] = f"=PIVOT({new_id},12,FALSE,FALSE)"
        dashboard["styles"][f"A{r+2}:H{r+2}"] = 5
        dashboard["styles"][f"A{r+3}:H{r+14}"] = 7
    # A visible formula audit complements clickable scorecards. Each primitive
    # PIVOT.VALUE cell uses the native "See records" action with filter context.
    dashboard["cells"]["A102"] = text(tr("KPI source audit · click a value to inspect native records", "تدقيق مصادر المؤشرات · اضغط القيمة لعرض السجلات الأصلية"))
    dashboard["merges"].append("A102:L102")
    dashboard["styles"]["A102:L102"] = 4
    for idx, m in enumerate(spec["metrics"]):
        r = 104+idx
        dashboard["cells"][f"A{r}"] = text(m["name"])
        dashboard["merges"].append(f"A{r}:H{r}")
        dashboard["merges"].append(f"I{r}:L{r}")
        dashboard["cells"][f"I{r}"] = data["cells"][f"B{idx+2}"] if "expression" not in m else f"=Data!B{idx+2}"
        dashboard["formats"][f"I{r}"] = 2 if m["unit"] == "percent" else (1 if m["unit"] == "currency" else 3)
        dashboard["styles"][f"A{r}:L{r}"] = 7
    note_row = 86
    for idx, note in enumerate(spec["notes"]):
        r = note_row+idx*3
        dashboard["cells"][f"A{r}"] = text(note)
        dashboard["merges"].append(f"A{r}:L{r+2}")
        dashboard["styles"][f"A{r}:L{r+2}"] = 6
    book = dict(version="18.5.10",sheets=[dashboard,data,dictionary],styles=styles,formats={"1":"#,##0.00","2":"0.0%","3":"#,##0"},borders={},revisionId="START_REVISION",uniqueFigureIds=True,settings={"locale":dict(name="English (US)",code="en_US",thousandsSeparator=",",decimalSeparator=".",dateFormat="yyyy-mm-dd",timeFormat="hh:mm:ss",formulaArgSeparator=",",weekStart=7)},pivots=pivots,pivotNextId=len(pivots)+1,customTableStyles={},globalFilters=filters,lists={},listNextId=1,chartOdooMenusReferences={},eidScorecardPivots=scorecard_pivots)

    return apply_reference_layout(book, key, spec, lang)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for key, spec in definitions().items():
        for lang in ("en", "ar"):
            target = OUT / f"{key}_{lang}.json"
            target.write_text(json.dumps(build(key,spec,lang), ensure_ascii=False, separators=(",",":"))+"\n", encoding="utf-8")
            print(target.relative_to(ROOT))


if __name__ == "__main__":
    main()
