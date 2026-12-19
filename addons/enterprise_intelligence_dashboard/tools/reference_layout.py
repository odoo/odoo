"""Reference-oriented presentation metadata over live native Spreadsheet cells.

Only the three supplied-reference workbooks are changed. Missing measurements
remain literal N/A cells with an explicit explanation, never synthetic charts.
"""

from copy import deepcopy
from uuid import NAMESPACE_URL, uuid5


QUANTS = [["location_id.usage", "=", "internal"], ["owner_id", "=", False]]
OPEN = [["state", "in", ["waiting", "confirmed", "assigned"]]]
QUANT_RELATIONS = {
    "warehouse": "warehouse_id", "location": "location_id",
    "product": "product_id", "category": "product_categ_id",
}
PICKING_RELATIONS = {"warehouse": "picking_type_id.warehouse_id", "partner": "partner_id"}
RULE_RELATIONS = {
    "warehouse": "warehouse_id", "location": "location_id",
    "product": "product_id", "category": "product_id.categ_id",
}


def apply_reference_layout(book, key, spec, lang):
    if key not in {"executive", "inventory", "warehouse"}:
        return book

    ar = lang == "ar"
    text = lambda en, arabic: arabic if ar else en
    translated = lambda pair: pair[1 if ar else 0] if isinstance(pair, tuple) else pair
    uid = lambda name: str(uuid5(NAMESPACE_URL, f"enterprise_intelligence_dashboard/{key}/{lang}/reference/{name}"))
    data = next(sheet for sheet in book["sheets"] if sheet["id"] == "data")
    dictionary = next(sheet for sheet in book["sheets"] if sheet["id"] == "methodology")
    dashboard = next(sheet for sheet in book["sheets"] if sheet["id"] == "dashboard")
    metrics = []
    filters = {item["id"] for item in book.get("globalFilters", [])}
    original = {source["key"]: (index + 1) for index, source in enumerate(spec["sources"])}

    def source_id(formula_id):
        return next(pid for pid, pivot in book["pivots"].items() if pivot["formulaId"] == str(formula_id))

    def native(name, model, domain, measures=None, rows=None, relations=None, date=None):
        number = max(int(pivot["formulaId"]) for pivot in book["pivots"].values()) + 1
        pid = uid("pivot/" + name)
        matching = {
            field: {"chain": chain, "type": "many2one"}
            for field, chain in (relations or {}).items() if field in filters
        }
        if date and "period" in filters:
            matching["period"] = {"chain": date, "type": "datetime", "offset": 0}
        book["pivots"][pid] = {
            "type": "ODOO", "model": model, "domain": deepcopy(domain), "context": {},
            "rows": [{"fieldName": field} for field in (rows or [])], "columns": [],
            "measures": deepcopy(measures or [{"id": "__count", "fieldName": "__count"}]),
            "formulaId": str(number), "name": translated(spec["title"]) + " · " + name,
            "fieldMatching": matching,
        }
        book["pivotNextId"] = number + 1
        return pid, str(number)

    def add(label_en, label_ar, formula=None, pivot=None, unit="count", definition=None,
            icon="fa-bar-chart", unavailable=False, existing=None):
        if existing is not None:
            row = existing + 2
        else:
            row = max(
                (int(address[1:]) for address in data["cells"] if address.startswith("B") and address[1:].isdigit()),
                default=1,
            ) + 1
        label = text(label_en, label_ar)
        explanation = translated(definition) if definition else text(
            "Native current-company source. Open the records to inspect the filtered population.",
            "مصدر Odoo الأصلي للشركة الحالية. افتح السجلات لفحص النطاق المفلتر.",
        )
        if formula is not None:
            data["cells"][f"B{row}"] = formula
        if unavailable:
            data["cells"][f"B{row}"] = "N/A"
        data["cells"][f"A{row}"] = label
        data["cells"][f"C{row}"] = unit
        model = book["pivots"][pivot]["model"] if pivot else "Unavailable"
        data["cells"][f"D{row}"] = model
        data.setdefault("formats", {})[f"B{row}"] = 2 if unit == "percent" else (1 if unit == "currency" else 3)
        rr = row + 2
        dictionary["cells"].update({
            f"A{rr}": label, f"B{rr}": explanation, f"C{rr}": model,
            f"D{rr}": "context", f"E{rr}": "'" + str(data["cells"][f"B{row}"]),
        })
        dictionary.setdefault("rows", {})[str(rr - 1)] = {"size": 74}
        metric = {"label": label, "row": row, "unit": unit, "definition": explanation, "icon": icon}
        if pivot:
            metric["pivotId"] = pivot
        if unavailable:
            metric["unavailable"] = True
        metrics.append(metric)
        return len(metrics) - 1

    def reuse(index, label_en=None, label_ar=None, icon="fa-bar-chart"):
        entry = spec["metrics"][index]
        name = entry["name"]
        pid = source_id(original[entry["source"]])
        return add(label_en or name[0], label_ar or name[1], pivot=pid,
                   unit=entry["unit"], definition=entry.get("definition") or spec["notes"][0],
                   icon=icon, existing=index)

    def missing(label_en, label_ar, need_en, need_ar, unit="count", icon="fa-info-circle"):
        return add(label_en, label_ar, unit=unit, definition=(need_en, need_ar), icon=icon, unavailable=True)

    def counted(label_en, label_ar, name, model, domain, distinct=None, relations=None, note=None, rows=None):
        measures = None if not distinct else [{"id": "distinct_count", "fieldName": distinct, "aggregator": "count_distinct"}]
        pid, fid = native(name, model, domain, measures, rows, relations)
        measure = "distinct_count" if distinct else "__count"
        return add(label_en, label_ar, f'=PIVOT.VALUE({fid},"{measure}")+0', pid, definition=note)

    quantity_cache = None

    def quantity(label_en, label_ar, field):
        nonlocal quantity_cache
        if quantity_cache is None:
            quantity_cache = native(
                "homogeneous_quantities", "stock.quant", QUANTS,
                [{"id": name, "fieldName": name, "aggregator": "sum"} for name in
                 ("quantity", "available_quantity", "reserved_quantity")]
                + [{"id": "uom_count", "fieldName": "product_uom_id", "aggregator": "count_distinct"}],
                ["product_id", "product_uom_id"], QUANT_RELATIONS,
            )
        pid, fid = quantity_cache
        return add(label_en, label_ar,
                   f'=IF(PIVOT.VALUE({fid},"uom_count")=1,PIVOT.VALUE({fid},"{field}")+0,"N/A")',
                   pid, unit="quantity", icon="fa-cubes", definition=(
                       "Current native quant quantity, shown only when all selected quant rows use exactly one product UOM. Multiple or absent units return N/A; no cross-category conversion is inferred.",
                       "كمية أرصدة Odoo الحالية؛ تعرض فقط عند وجود وحدة قياس واحدة بالضبط في السجلات المختارة. تعدد الوحدات أو غيابها يعرض N/A دون تحويلات مفترضة.",
                   ))

    def reorder_count():
        return counted("Rules requiring replenishment", "قواعد تحتاج إعادة توريد", "reorder_required",
                       "stock.warehouse.orderpoint", [["active", "=", True], ["qty_to_order", ">", 0]],
                       relations=RULE_RELATIONS, note=(
                           "Count of active native orderpoints with a positive native suggested order quantity. Review suggestions in Odoo; no procurement is executed.",
                           "عدد قواعد Odoo النشطة ذات كمية إعادة طلب مقترحة موجبة. المقترحات للمراجعة داخل أودو؛ لا تنفذ مشتريات تلقائياً.",
                       ))

    def unavailable_ratio(label_en, label_ar):
        return missing(label_en, label_ar,
                       "Requires an approved measurement definition and reconciled historical numerator/denominator. Current balances alone cannot calculate this ratio.",
                       "يتطلب تعريف قياس معتمداً وبسطاً ومقاماً تاريخيين مطابقين. الأرصدة الحالية وحدها لا تكفي لاحتسابه.",
                       "percent")

    top, bottom, alerts = [], [], []

    def alert(index, detail_en, detail_ar, severity="warning", icon="fa-exclamation-triangle"):
        metric = metrics[index]
        if metric.get("pivotId"):
            alerts.append({"label": metric["label"], "row": metric["row"], "pivotId": metric["pivotId"],
                           "detail": text(detail_en, detail_ar), "severity": severity, "icon": icon})

    if key == "executive":
        sales, receipts, ar_debt, stock = reuse(0, icon="fa-line-chart"), reuse(1, icon="fa-money"), reuse(2, icon="fa-credit-card"), reuse(4, icon="fa-cubes")
        allocation_pid, allocation_fid = native("allocated_stock_value", "stock.quant", QUANTS,
            [{"id": field, "fieldName": field, "aggregator": "sum"} for field in ("eid_available_value", "eid_reserved_value")],
            relations=QUANT_RELATIONS)
        allocation_note = ("Allocated current native quant cost: reserved value = native value × reserved quantity ÷ on-hand quantity; free value is the remainder. No separate reservation-specific or historical costing is claimed.", "توزيع التكلفة الحالية لرصيد Odoo: قيمة المحجوز = قيمة الرصيد الأصلية × الكمية المحجوزة ÷ الكمية الفعلية، وقيمة المتاح هي الباقي. لا تمثل تكلفة مستقلة للحجز أو تقييماً تاريخياً.")
        free_value = add("Free stock · allocated cost", "قيمة المخزون المتاح", f'=PIVOT.VALUE({allocation_fid},"eid_available_value")+0', allocation_pid, "currency", allocation_note, "fa-cubes")
        reserved_value = add("Reserved · allocated cost", "قيمة المخزون المحجوز", f'=PIVOT.VALUE({allocation_fid},"eid_reserved_value")+0', allocation_pid, "currency", allocation_note, "fa-lock")
        turnover = missing("Inventory turnover", "معدل دوران المخزون", "Requires period COGS and reconciled average inventory cost, not closing inventory alone.", "يتطلب تكلفة بضاعة مباعة للفترة ومتوسط قيمة مخزون مطابقاً؛ الرصيد الختامي وحده لا يكفي.", "ratio")
        dio = missing("Inventory days (DIO)", "أيام المخزون DIO", "Requires period COGS, opening/closing inventory and a stated period-day convention.", "يتطلب تكلفة المبيعات والمخزون الافتتاحي والختامي وتعريف أيام الفترة.", "days")
        stockout = missing("Stockout rate", "معدل نفاد المخزون", "Requires SKU-day availability history and an approved eligible SKU/planned-day population.", "يتطلب تاريخ توافر الصنف بالأيام وتعريف الأصناف وأيام التوافر المخطط المؤهلة.", "percent")
        top = [sales, receipts, ar_debt, stock, free_value, reserved_value, turnover, dio, stockout]
        overdue = reuse(3, icon="fa-clock-o")
        quant_records = add("Current owned quant records", "سجلات أرصدة مملوكة", '=PIVOT.VALUE(' + str(original["stock"]) + ',"__count")+0', source_id(original["stock"]))
        skus = counted("SKUs with positive balances", "أصناف بسجلات رصيد موجب", "positive_skus", "stock.quant", QUANTS + [["quantity", ">", 0]], "product_id", QUANT_RELATIONS)
        on_hand = quantity("On-hand · one UOM only", "الكمية الفعلية · وحدة واحدة", "quantity")
        free_qty = quantity("Free quantity · one UOM only", "الكمية الحرة · وحدة واحدة", "available_quantity")
        reserved_qty = quantity("Reserved · one UOM only", "المحجوز · وحدة واحدة", "reserved_quantity")
        open_ops, late_ops, done_ops = reuse(6), reuse(5), reuse(7)
        reorder = reorder_count()
        accuracy = unavailable_ratio("Inventory accuracy", "دقة الجرد")
        fill = unavailable_ratio("Order fill rate", "معدل استيفاء الطلبات")
        ccc = missing("Cash conversion cycle", "دورة التحويل النقدي", "Requires approved and reconciled DIO, DSO and DPO on one period basis.", "يتطلب DIO وDSO وDPO معتمدة ومطابقة على أساس فترة موحد.", "days")
        bottom = [overdue, quant_records, skus, on_hand, free_qty, reserved_qty, open_ops, late_ops, done_ops, reorder, accuracy, fill, ccc]
        alert(overdue, "Current positive overdue receivable balances.", "أرصدة مدينة حالية تجاوزت تاريخ الاستحقاق.", "danger")
        alert(late_ops, "Open operations scheduled before today.", "عمليات مفتوحة بتاريخ مخطط قبل اليوم.", "danger")
        alert(reorder, "Native replenishment suggestions awaiting review.", "مقترحات إعادة توريد أصلية تحتاج المراجعة.")
    elif key == "inventory":
        value = reuse(0, icon="fa-cubes")
        on_hand = quantity("On-hand · one UOM only", "الكمية الفعلية · وحدة واحدة", "quantity")
        free_qty = quantity("Free quantity · one UOM only", "الكمية الحرة · وحدة واحدة", "available_quantity")
        reserved_qty = quantity("Reserved · one UOM only", "المحجوز · وحدة واحدة", "reserved_quantity")
        skus = counted("SKUs with positive balances", "أصناف بسجلات رصيد موجب", "positive_skus", "stock.quant", QUANTS + [["quantity", ">", 0]], "product_id", QUANT_RELATIONS)
        negative, reserved, rules = reuse(2), reuse(3), reuse(4)
        reorder = reorder_count()
        explicit_owner = reuse(5, "Explicit-owner quant records", "سجلات أرصدة بمالك محدد")
        metrics[explicit_owner]["definition"] = text("Quant records with an explicit owner. This is not automatically third-party ownership; the owner may be the company's partner.", "سجلات برصيد ذي مالك محدد؛ لا تعني تلقائياً ملكية طرف ثالث فقد يكون المالك شريك الشركة نفسها.")
        lots = counted("Lots with positive balances", "تشغيلات بسجلات رصيد موجب", "positive_lots", "stock.quant", QUANTS + [["quantity", ">", 0], ["lot_id", "!=", False]], "lot_id", QUANT_RELATIONS)
        locations = counted("Locations with positive balances", "مواقع بسجلات رصيد موجب", "positive_locations", "stock.quant", QUANTS + [["quantity", ">", 0]], "location_id", QUANT_RELATIONS)
        turnover = missing("Inventory turnover", "معدل دوران المخزون", "Requires reconciled period COGS and average inventory cost.", "يتطلب تكلفة مبيعات الفترة ومتوسط تكلفة مخزون مطابقاً.", "ratio")
        dio = missing("Inventory days (DIO)", "أيام المخزون DIO", "Requires reconciled COGS, average stock and a period-day policy.", "يتطلب تكلفة مبيعات ومتوسط مخزون مطابقين وتعريف أيام الفترة.", "days")
        coverage = missing("Forward coverage days", "أيام التغطية المستقبلية", "Requires eligible demand history/forecast and a product-unit-specific planning policy.", "يتطلب طلباً تاريخياً أو متوقعاً مؤهلاً وسياسة تخطيط خاصة بالصنف ووحدته.", "days")
        top = [value, on_hand, free_qty, reserved_qty, skus, negative, reserved, rules, reorder, explicit_owner, lots, locations, turnover, dio, coverage]
        alert(negative, "Negative quant records require review by product and location.", "راجع سجلات الرصيد السالب حسب الصنف والموقع.", "danger")
        alert(reorder, "Review native suggested replenishment quantities.", "راجع كميات إعادة الطلب المقترحة في أودو.")
        alert(reserved, "Reservation count is a current quant-record count, not a quantity total.", "العدد لسجلات الأرصدة ذات الحجز وليس إجمالي الكميات.", "info", "fa-lock")
    else:
        open_ops, late_ops, done_ops = reuse(0), reuse(1), reuse(2)
        incoming, outgoing, backorders, rules = reuse(3), reuse(4), reuse(5), reuse(6)
        ready = counted("Ready operations", "عمليات جاهزة", "ready_ops", "stock.picking", [["state", "=", "assigned"]], relations=PICKING_RELATIONS)
        open_formula = original["open"]
        ready_formula = book["pivots"][metrics[ready]["pivotId"]]["formulaId"]
        readiness = add("Open-operation readiness", "جاهزية عمليات المستودعات",
            f'=IF(PIVOT.VALUE({open_formula},"__count")=0,"N/A",PIVOT.VALUE({ready_formula},"__count")/PIVOT.VALUE({open_formula},"__count"))',
            source_id(open_formula), "percent",
            ("Ready/assigned operations divided by open waiting/confirmed/assigned operations. This is queue readiness, not warehouse capacity utilization. No open operations returns N/A.",
             "العمليات الجاهزة مقسومة على العمليات المفتوحة في حالات الانتظار والتأكيد والجاهزية. تقيس جاهزية قائمة العمل ولا تقيس إشغال السعة التخزينية. غياب عمليات مفتوحة يعرض N/A."), "fa-tachometer")
        internal = counted("Open internal transfers", "تحويلات داخلية مفتوحة", "open_internal", "stock.picking", OPEN + [["picking_type_code", "=", "internal"]], relations=PICKING_RELATIONS)
        done_in_pid, done_in_fid = native("done_receipts", "stock.picking", [["state", "=", "done"], ["picking_type_code", "=", "incoming"]], relations=PICKING_RELATIONS, date="date_done")
        done_in = add("Completed receipts", "استلامات منفذة", f'=PIVOT.VALUE({done_in_fid},"__count")+0', done_in_pid)
        done_out_pid, done_out_fid = native("done_deliveries", "stock.picking", [["state", "=", "done"], ["picking_type_code", "=", "outgoing"]], relations=PICKING_RELATIONS, date="date_done")
        done_out = add("Completed deliveries", "تسليمات منفذة", f'=PIVOT.VALUE({done_out_fid},"__count")+0', done_out_pid)
        top = [done_ops, open_ops, late_ops, incoming, outgoing, backorders, ready, internal, done_in, done_out]
        reorder = reorder_count()
        reserved_skus = counted("SKUs with reservations", "أصناف لها حجوزات", "reserved_skus", "stock.quant", QUANTS + [["reserved_quantity", ">", 0]], "product_id", QUANT_RELATIONS)
        accuracy = unavailable_ratio("Inventory accuracy", "دقة الجرد")
        fill = unavailable_ratio("Order fill rate", "معدل استيفاء الطلبات")
        utilization = missing("Warehouse utilization", "إشغال المستودعات", "Requires usable capacity and measured occupancy in one compatible capacity unit for actual locations.", "يتطلب سعة قابلة للاستخدام وإشغالاً مقاساً بوحدة سعة متجانسة للمواقع الفعلية.", "percent")
        picking_accuracy = unavailable_ratio("Picking accuracy", "دقة الالتقاط")
        bottom = [rules, reorder, reserved_skus, accuracy, fill, utilization, picking_accuracy]
        alert(late_ops, "Open operations scheduled before today.", "عمليات مفتوحة بتاريخ مخطط قبل اليوم.", "danger")
        alert(backorders, "Current open transfers linked to an earlier transfer.", "عمليات مفتوحة مرتبطة بعملية سابقة.")
        alert(reorder, "Native rules with positive order suggestions; no orders are created here.", "قواعد أصلية بمقترحات موجبة؛ لا تنشئ اللوحة أوامر شراء.")
        alert(ready, "Native Ready state; this does not certify full order fill or picking accuracy.", "حالة جاهز الأصلية لا تثبت استيفاء الطلب بالكامل أو دقة الالتقاط.", "info", "fa-check-circle")

    chart_figures = [figure for figure in dashboard.get("figures", []) if figure.get("data", {}).get("type", "").startswith("odoo_")]
    panels = [{"title": figure["data"]["title"]["text"], "chartIndex": index} for index, figure in enumerate(chart_figures)]
    if key == "inventory":
        panels = panels[:2] + [
            {"title": text("Remaining-stock aging", "أعمار المخزون المتبقي"), "kind": "unavailable", "note": text("Requires receipt/remaining-quantity aging and approved age buckets; quant incoming date is not sufficient.", "يتطلب تتبع أعمار الكميات المتبقية من الاستلامات وشرائح معتمدة؛ تاريخ دخول الرصيد وحده لا يكفي.")},
            {"title": text("Movement classification · FSN", "تصنيف حركة المخزون · FSN"), "kind": "unavailable", "note": text("Configure eligible demand/issue history, frequency, seasonality and classification thresholds before calculating FSN.", "يلزم تعريف الطلب والصرف المؤهل وتكرار الحركة والموسمية وحدود التصنيف قبل احتساب FSN.")},
        ]
    elif key == "warehouse":
        panels = panels[:3] + [{"title": text("Warehouse capacity heatmap", "خريطة إشغال المستودعات"), "kind": "unavailable", "note": text("Define real location layout, usable capacities and measured occupancy before displaying a heatmap.", "عرّف تخطيط المواقع الفعلية والسعات القابلة للاستخدام والإشغال المقاس قبل عرض خريطة حرارية.")}]

    tables = []
    for index, (_source, title, _measures) in enumerate(spec.get("tables", [])):
        pid = str(uuid5(NAMESPACE_URL, f"enterprise_intelligence_dashboard/{key}/{lang}/table-pivot/{index}"))
        pivot = book["pivots"][pid]
        tables.append({"title": translated(title), "pivotId": pid, "formulaId": pivot["formulaId"],
                       "measures": [measure["id"] for measure in pivot["measures"]]})

    native_panels = [{"title": figure["data"]["title"]["text"], "chartIndex": index}
                     for index, figure in enumerate(chart_figures)]
    if key == "executive":
        panels = [native_panels[0], native_panels[2], native_panels[1],
                  {"title": tables[0]["title"], "kind": "table", "tableIndex": 0},
                  native_panels[3], {"title": tables[1]["title"], "kind": "table", "tableIndex": 1}]
    elif key == "inventory":
        panels = [native_panels[1], native_panels[0], native_panels[2], native_panels[3]] + panels[2:]
    else:
        panels = [native_panels[1], {"title": metrics[readiness]["label"], "kind": "gauge", "metricIndex": readiness}, native_panels[0], native_panels[2], panels[-1],
                  {"title": tables[0]["title"], "kind": "table", "tableIndex": 0}]

    titles = {
        "executive": text("Sales, Collections & Inventory Command Center", "مركز قيادة المبيعات والتحصيل والمخزون"),
        "inventory": text("Advanced Inventory Intelligence", "لوحة تحليلات المخزون المتقدمة"),
        "warehouse": text("Warehouse & Replenishment Operations", "لوحة عمليات المستودعات وإعادة التوريد"),
    }

    book["eidPresentation"] = {
        "key": key, "title": titles[key], "metrics": metrics,
        "top": top, "bottom": bottom, "alerts": alerts,
        "charts": [figure["id"] for figure in chart_figures], "panels": panels, "tables": tables,
        "notes": [text(
            "N/A identifies an unavailable measurement or an incompatible unit scope. No sample values, inferred targets or synthetic performance arrows are displayed.",
            "تشير N/A إلى قياس غير متاح أو نطاق وحدات غير متجانس. لا تعرض قيم تجريبية أو مستهدفات أو أسهم أداء مفترضة.",
        )],
    }
    for figure in chart_figures:
        chart = figure["data"]
        chart["title"]["fontSize"] = 11
        if chart["type"] in {"odoo_line", "odoo_bar"}:
            color = "#D4A843" if key == "executive" and figure == chart_figures[1] else "#2457A7"
            chart["dataSets"] = [{"backgroundColor": color, "borderColor": color}]
    data["rowNumber"] = max(data.get("rowNumber", 80), max(m["row"] for m in metrics) + 4)
    dictionary["rowNumber"] = max(dictionary.get("rowNumber", 90), max(m["row"] for m in metrics) + 6)
    return book
