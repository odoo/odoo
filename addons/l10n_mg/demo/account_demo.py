from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import Command, fields, models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    @template("mg", "res.company", demo=True)
    def _get_mg_demo_data_res_company(self) -> dict:
        # Start the accounting at the beginning of the year of the demo entries, so that their returns exist
        return {
            self.env.company.id: {
                "account_opening_date": self._get_mg_demo_period().replace(
                    month=1,
                    day=1,
                ),
            },
        }

    @template("mg", "account.tax", demo=True)
    def _get_mg_demo_data_account_tax(self) -> dict:
        # l10n_account_withholding_tax adds a generic 2% withholding tax to the demo products, booked on the account of
        # the first purchase tax: 44566, the deductible VAT. The Malagasy withholding taxes are not supported yet.
        if "is_withholding_tax" not in self.env["account.tax"]._fields:
            return {}
        return {"withholding_demo_tax": {"active": False}}

    @template("mg", "res.partner", demo=True)
    def _get_mg_demo_data_res_partner(self) -> dict:
        company = self.env.company
        return {
            "mg_partner_demo_customer": {
                "name": "Société Malgache de Négoce",
                "is_company": True,
                "company_id": company.id,
                "country_id": "base.mg",
                "street": "Lot IVG 12, Behoririka",
                "city": "Antananarivo",
                "vat": "4000123456",
                "additional_identifiers": {"MG_STAT": "46901112009000111"},
            },
            "mg_partner_demo_supplier": {
                "name": "Fournitures Ankorondrano SARL",
                "is_company": True,
                "company_id": company.id,
                "country_id": "base.mg",
                "street": "Rue Ravoninahitriniarivo, Ankorondrano",
                "city": "Antananarivo",
                "vat": "4000654321",
                "additional_identifiers": {"MG_STAT": "46521112012000222"},
            },
            "mg_partner_demo_foreign_customer": {
                "name": "Comptoir Océan Indien SAS",
                "is_company": True,
                "company_id": company.id,
                "country_id": "base.fr",
                "street": "12 Quai de la Joliette",
                "city": "Marseille",
                "zip": "13002",
            },
            "mg_partner_demo_nonresident_provider": {
                "name": "Indian Ocean Consulting Ltd",
                "is_company": True,
                "company_id": company.id,
                "country_id": "base.mu",
                "street": "Cybercity Tower 1",
                "city": "Ebène",
            },
        }

    @template("mg", "account.move", demo=True)
    def _get_mg_demo_data_move(self) -> dict:
        moves = {
            self.company_xmlid(xmlid): values
            for xmlid, values in self._get_mg_demo_moves().items()
        }
        # The demo data of an installed module is loaded again on every company with a chart: skip the entries
        # that exist already, as they are posted and can't be rewritten
        return {
            xmlid: values
            for xmlid, values in moves.items()
            if not self.ref(xmlid, raise_if_not_found=False)
        }

    def _post_load_demo_data(self, template_code: str) -> None:
        super()._post_load_demo_data(template_code)
        if template_code != "mg":
            return
        moves = self.env["account.move"]
        for xmlid in self._get_mg_demo_moves():
            moves |= self.ref(xmlid, raise_if_not_found=False)
        moves.filtered(lambda m: m.state == "draft").action_post()

    def _get_mg_demo_moves(self) -> dict:
        """Entries of the previous month, whose monthly returns are due this month."""
        if self.env.company.l10n_mg_tax_regime == "is":
            return {
                # Synthetic tax return: the turnover, without VAT
                "mg_demo_invoice_is": self._get_mg_demo_invoice(
                    "out_invoice",
                    "mg_partner_demo_customer",
                    5,
                    [
                        (
                            "Produits artisanaux",
                            "mg_account_707",
                            1_200_000,
                            ["mg_tax_sale_not_subject"],
                        ),
                    ],
                ),
                # IRSA return
                "mg_demo_entry_salaries": self._get_mg_demo_salaries(800_000, 60_000),
            }
        return {
            # VAT return: boxes 01 and 06, and the VAT annex
            "mg_demo_invoice_vat_20": self._get_mg_demo_invoice(
                "out_invoice",
                "mg_partner_demo_customer",
                5,
                [
                    (
                        "Riz de luxe, 50 sacs",
                        "mg_account_707",
                        1_000_000,
                        ["mg_tax_sale_20"],
                    ),
                    (
                        "Installation et formation",
                        "mg_account_706",
                        500_000,
                        ["mg_tax_sale_20"],
                    ),
                ],
            ),
            # VAT return: box 03 (export)
            "mg_demo_invoice_export": self._get_mg_demo_invoice(
                "out_invoice",
                "mg_partner_demo_foreign_customer",
                8,
                [
                    (
                        "Vanille Bourbon, 20 kg",
                        "mg_account_707",
                        800_000,
                        ["mg_tax_sale_0_export"],
                    ),
                ],
            ),
            # VAT return: boxes 09 and 12
            "mg_demo_bill_vat_20": self._get_mg_demo_invoice(
                "in_invoice",
                "mg_partner_demo_supplier",
                12,
                [("Marchandises", "mg_account_607", 600_000, ["mg_tax_purchase_20"])],
                ref="FA-2026-0142",
            ),
            # Intermittent VAT return (I01, I02), and its deduction on the VAT return (box 15)
            "mg_demo_bill_nonresident": self._get_mg_demo_invoice(
                "in_invoice",
                "mg_partner_demo_nonresident_provider",
                20,
                [
                    (
                        "Conseil informatique",
                        "mg_account_622",
                        1_000_000,
                        ["mg_tax_purchase_20_rc"],
                    ),
                ],
                ref="IOC-2026-031",
            ),
            # IRSA return
            "mg_demo_entry_salaries": self._get_mg_demo_salaries(3_000_000, 350_000),
        }

    def _get_mg_demo_period(self) -> date:
        return fields.Date.context_today(self) - relativedelta(months=1)

    def _get_mg_demo_invoice(
        self,
        move_type: str,
        partner: str,
        day: int,
        lines: list[tuple[str, str, float, list[str]]],
        ref: str | None = None,
    ) -> dict:
        invoice_date = self._get_mg_demo_period().replace(day=day)
        return {
            "move_type": move_type,
            "partner_id": partner,
            "invoice_date": invoice_date,
            "date": invoice_date,
            "ref": ref,
            "invoice_line_ids": [
                Command.create(
                    {
                        "name": name,
                        "account_id": account,
                        "quantity": 1,
                        "price_unit": price_unit,
                        "tax_ids": [Command.set(taxes)],
                    },
                )
                for name, account, price_unit, taxes in lines
            ],
        }

    def _get_mg_demo_salaries(self, gross: float, irsa: float) -> dict:
        """Payroll entry of the month: the IRSA withheld on the salaries feeds the IRSA return."""
        return {
            "move_type": "entry",
            "journal_id": "general",
            "date": self._get_mg_demo_period().replace(day=28),
            "ref": "Salaires du mois",
            "line_ids": [
                Command.create(
                    {
                        "name": "Salaires bruts",
                        "account_id": "mg_account_641",
                        "debit": gross,
                    },
                ),
                Command.create(
                    {
                        "name": "IRSA retenu",
                        "account_id": "mg_account_4421",
                        "credit": irsa,
                    },
                ),
                Command.create(
                    {
                        "name": "Salaires nets à payer",
                        "account_id": "mg_account_421",
                        "credit": gross - irsa,
                    },
                ),
            ],
        }
