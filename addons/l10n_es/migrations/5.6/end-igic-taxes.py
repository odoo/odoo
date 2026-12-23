from odoo import SUPERUSER_ID, Command, api

PREFIX = "account_tax_template_"
# Taxes added: reverse charge of goods inside the Canary Islands and investment goods bought from retail traders
NEW_TAXES = tuple(
    PREFIX + name
    for name in (
        "igic_ISP3_b", "igic_ISP5_b", "igic_ISP7_b", "igic_ISP95_b", "igic_ISP15_b", "igic_ISP20_b",
        "igic_ISP3_inv", "igic_ISP7_inv", "igic_ISP95_inv", "igic_ISP15_inv",
        "igic_sop_3_inv_cmino", "igic_sop_7_inv_cmino", "igic_sop_9_5_inv_cmino", "igic_sop_15_inv_cmino",
    )
)
# Withholdings and customs taxes shared with the mainland
SHARED_TAXES = tuple(
    PREFIX + name
    for name in (
        "s_irpf9", "s_irpf15", "s_irpf19a", "p_irpf9", "p_irpf15", "p_irpf19a", "p_iva_isub", "p_dua_exempt",
    )
)


def _is_missing_position(name, position):
    """Whether the fiscal position had to include the tax and did not: the other links are up to the user."""
    if PREFIX + name in SHARED_TAXES or name in ("igic_re_ex", "igic_p_ex"):
        return position.endswith("_canary")
    if name.startswith("igic_sop_5"):
        return position != "fp_canary_1"
    return position == "fp_retailer_canary" and name.startswith("igic_sop_") and name.endswith("_s")


def _is_missing_original(name, original):
    """Whether the tax had to replace the original one and did not: the other links are up to the user."""
    if PREFIX + name in SHARED_TAXES or (name.startswith("igic_sop_") and name.endswith("_cmino")):
        return True
    if name == original:
        return name.endswith("_s") or name in ("igic_re_ex", "igic_p_ex") or name.startswith("igic_sop_5")
    return original == "igic_r_5" or original.startswith("igic_sop_5")


def _rename_duplicates(env, company, new_taxes):
    """Same as a reload of the chart template: the names must be unique."""
    for values in new_taxes.values():
        env["account.tax"].search([
            ("company_id", "child_of", company.id),
            ("name", "=", values["name"]),
            ("type_tax_use", "=", values["type_tax_use"]),
            ("tax_scope", "=", values.get("tax_scope") or False),
            ("country_id", "=", env.ref("base.es").id),
        ]).name = f"[old] {values['name']}"


def _tag_ids(line_vals):
    return [tag_id for command in line_vals.get("tag_ids") or [] for tag_id in command[2]]


def _fix_rate_in_name(tax, values):
    # Investment goods at 5% were called 3%, and the import surcharges had the rate of the tax instead of their own
    old_rate = 3 if tax.amount == 3 else round(tax.amount * 10, 2)
    names = {}
    for lang, _name in tax.env["res.lang"].get_installed():
        new_name = (lang.startswith("es") and values.get("name@es")) or values["name"]
        if tax.with_context(lang=lang).name == f"IGIC {old_rate:g}% {new_name.rsplit(' ', 1)[-1]}":
            names[lang] = new_name
    if names:
        tax.update_field_translations("name", names)


def migrate(cr, version):
    # A reload of the chart template neither updates the existing taxes nor respects the ones archived by the user:
    # update only what was wrong in the IGIC taxes, as long as the user did not change it.
    env = api.Environment(cr, SUPERUSER_ID, {})
    info_tags = env["account.account.tag"].search([
        ("applicability", "=", "taxes"),
        ("country_id", "=", env.ref("base.es").id),
        ("name", "in", ("mod420[46]", "mod420[47]")),
    ])
    companies = env["res.company"].search([("chart_template", "=like", "es%"), ("parent_id", "=", False)])
    for company in companies:
        ChartTemplate = env["account.chart.template"].with_company(company)

        def ref(xmlid):
            return ChartTemplate.ref(xmlid, raise_if_not_found=False)

        def refs(xmlids):
            return [record for xmlid in (xmlids or "").split(",") if xmlid and (record := ref(xmlid))]

        tax_data = {
            xmlid: values
            for xmlid, values in ChartTemplate._get_chart_template_model_data(company.chart_template, "account.tax").items()
            if values.get("l10n_es_applicability") == "03" or xmlid in SHARED_TAXES
        }
        deductible_account = ref("account_common_canary_4727")
        to_activate = env["account.tax"]
        new_taxes = {}
        for xmlid, values in tax_data.items():
            tax = ref(xmlid)
            if not tax:
                # Do not create again the taxes deleted by the user
                if xmlid in NEW_TAXES:
                    new_taxes[xmlid] = values
                continue
            # The links to archived taxes are neither read nor removed otherwise
            tax = tax.with_context(active_test=False)
            name = xmlid.removeprefix(PREFIX)
            vals = {}
            if xmlid not in SHARED_TAXES:
                if tax.l10n_es_type in (False, "sujeto") and values.get("l10n_es_type"):
                    vals["l10n_es_type"] = values["l10n_es_type"]
                if values.get("l10n_es_bien_inversion"):
                    vals["l10n_es_bien_inversion"] = True
                for field in ("l10n_es_exempt_reason", "l10n_es_regime_code", "invoice_legal_notes"):
                    if not tax[field] and values.get(field):
                        vals[field] = values[field]
            if name in ("p_iva_isub", "p_dua_exempt") and tax.l10n_es_applicability == "01":
                vals["l10n_es_applicability"] = False
                to_activate += tax
            elif name.endswith("_group") and not tax.l10n_es_applicability:
                vals["l10n_es_applicability"] = "03"
                to_activate += tax
            if name == "igic_sop_5_inv" and tax.amount == 3:
                _fix_rate_in_name(tax, values)
                vals["amount"] = 5
            if name.startswith("igic_sop_5") and tax.tax_group_id == ref("tax_group_igic_3") and ref("tax_group_igic_5"):
                vals["tax_group_id"] = ref("tax_group_igic_5").id
            if name.endswith("_cmino") and values["amount_type"] == "division" and tax.amount_type == "percent":
                vals.update(amount_type="division", price_include_override="tax_included")

            vals["fiscal_position_ids"] = [
                Command.link(position.id)
                for position_xmlid in (values.get("fiscal_position_ids") or "").split(",")
                if _is_missing_position(name, position_xmlid) and (position := ref(position_xmlid))
            ]
            originals = refs(values.get("original_tax_ids"))
            vals["original_tax_ids"] = [
                Command.link(original.id)
                for original_xmlid in (values.get("original_tax_ids") or "").split(",")
                if _is_missing_original(name, original_xmlid.removeprefix(PREFIX)) and (original := ref(original_xmlid))
            ]
            if name.startswith("igic_p_re") or (name.startswith("igic_sop_") and name.endswith("_s")):
                rate_taxes = refs(",".join(xid for xid in tax_data if xid.startswith(f"{PREFIX}igic_sop_")))
                vals["original_tax_ids"] += [
                    Command.unlink(original.id)
                    for original in tax.original_tax_ids
                    if original in rate_taxes and original not in originals
                ]
            tax.write(vals)

            if name == "igic_sop_cmino":
                # Exempt purchase, nothing to deduct
                tax.repartition_line_ids.tag_ids = [Command.clear()]
            if name.startswith("igic_p_re"):
                _fix_rate_in_name(tax, values)
                for line in tax.repartition_line_ids:
                    line.tag_ids = [Command.clear()]
                    if line.account_id == deductible_account:
                        line.account_id = False
            for _command, _id, line_vals in values.get("repartition_line_ids", []):
                if tag_ids := [tag_id for tag_id in _tag_ids(line_vals) if tag_id in info_tags.ids]:
                    lines = tax.repartition_line_ids.filtered(
                        lambda line: (line.document_type, line.repartition_type)
                        == (line_vals["document_type"], line_vals["repartition_type"]),
                    )
                    lines.tag_ids = [Command.link(tag_id) for tag_id in tag_ids]

        if new_taxes:
            for values in new_taxes.values():
                # Leave out what the user deleted
                for field in ("fiscal_position_ids", "original_tax_ids"):
                    values[field] = ",".join(xmlid for xmlid in (values.get(field) or "").split(",") if xmlid and ref(xmlid))
            _rename_duplicates(env, company, new_taxes)
            data = {"account.tax": new_taxes}
            ChartTemplate._pre_load_data(company.chart_template, company, {}, data)
            ChartTemplate._load_data(data)
            to_activate += env["account.tax"].union([ref(xmlid) for xmlid in new_taxes])
        if company._l10n_es_is_canary():
            to_activate.active = True
    # Only adds the missing ones: the names and notes set above come in English
    env["account.chart.template"]._load_translations(companies=companies)

    # Report the operations already invoiced in the boxes 46 and 47
    env.flush_all()
    cr.execute(
        """
        INSERT INTO account_account_tag_account_move_line_rel (account_move_line_id, account_account_tag_id)
             SELECT DISTINCT aml.id, tag_rel.account_account_tag_id
               FROM account_account_tag_account_tax_repartition_line_rel tag_rel
               JOIN account_tax_repartition_line rl
                 ON rl.id = tag_rel.account_tax_repartition_line_id
                AND rl.repartition_type = 'base'
               JOIN account_move_line_account_tax_rel tax_rel
                 ON tax_rel.account_tax_id = rl.tax_id
               JOIN account_move_line aml
                 ON aml.id = tax_rel.account_move_line_id
                AND aml.tax_repartition_line_id IS NULL
              WHERE tag_rel.account_account_tag_id = ANY(%s)
        ON CONFLICT DO NOTHING
        """,
        [info_tags.ids],
    )
    env["account.move.line"].invalidate_model(["tax_tag_ids"])
