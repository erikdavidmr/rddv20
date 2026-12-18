from odoo import _, api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    rdd_manual_invoice_ids = fields.Many2many(
        "account.move",
        "rdd_account_move_sale_order_rel",
        "sale_order_id",
        "move_id",
        string="Facturas vinculadas manualmente",
        readonly=True,
    )
    rdd_all_invoice_ids = fields.Many2many(
        "account.move",
        compute="_compute_rdd_all_invoice_ids",
        string="Facturas relacionadas (total)",
    )
    rdd_invoice_count = fields.Integer(
        string="Facturas vinculadas",
        compute="_compute_rdd_payment_tracking",
        store=True,
    )
    rdd_invoiced_amount = fields.Monetary(
        string="Total facturado",
        compute="_compute_rdd_payment_tracking",
        store=True,
        currency_field="currency_id",
    )
    rdd_paid_cash = fields.Monetary(
        string="Cobrado efectivo",
        compute="_compute_rdd_payment_tracking",
        store=True,
        currency_field="currency_id",
    )
    rdd_paid_bank = fields.Monetary(
        string="Cobrado banco / transf.",
        compute="_compute_rdd_payment_tracking",
        store=True,
        currency_field="currency_id",
    )
    rdd_paid_amount = fields.Monetary(
        string="Total cobrado",
        compute="_compute_rdd_payment_tracking",
        store=True,
        currency_field="currency_id",
    )
    rdd_residual_amount = fields.Monetary(
        string="Saldo por cobrar (CxC)",
        compute="_compute_rdd_payment_tracking",
        store=True,
        currency_field="currency_id",
    )
    rdd_payment_percent = fields.Float(
        string="% Cobrado",
        compute="_compute_rdd_payment_tracking",
        store=True,
    )
    rdd_payment_dates = fields.Char(
        string="Fechas de pago",
        compute="_compute_rdd_payment_tracking",
        store=True,
    )
    rdd_payment_status = fields.Selection(
        [
            ("not_invoiced", "Sin factura"),
            ("unpaid", "Por cobrar (CxC)"),
            ("partial", "Pago parcial"),
            ("paid", "Pagado"),
        ],
        string="Estado de cobro",
        compute="_compute_rdd_payment_tracking",
        store=True,
        index=True,
    )
    rdd_unapplied_partner_credit = fields.Monetary(
        string="Pagos del cliente por aplicar",
        compute="_compute_rdd_unapplied_partner_credit",
        currency_field="currency_id",
        help="Saldo de pagos o créditos publicados del cliente aún sin aplicar a ninguna factura en esta empresa.",
    )

    @api.depends(
        "invoice_ids",
        "invoice_ids.state",
        "invoice_ids.move_type",
        "rdd_manual_invoice_ids",
        "rdd_manual_invoice_ids.state",
        "rdd_manual_invoice_ids.move_type",
    )
    def _compute_rdd_all_invoice_ids(self):
        for order in self:
            order.rdd_all_invoice_ids = (order.invoice_ids | order.rdd_manual_invoice_ids).filtered(
                lambda inv: inv.move_type == "out_invoice" and inv.state == "posted"
            )

    @api.depends(
        "state",
        "amount_total",
        "currency_id",
        "invoice_ids",
        "invoice_ids.state",
        "invoice_ids.move_type",
        "invoice_ids.amount_total",
        "invoice_ids.amount_residual",
        "invoice_ids.payment_state",
        "invoice_ids.matched_payment_ids",
        "invoice_ids.matched_payment_ids.state",
        "invoice_ids.matched_payment_ids.amount",
        "rdd_manual_invoice_ids",
        "rdd_manual_invoice_ids.state",
        "rdd_manual_invoice_ids.move_type",
        "rdd_manual_invoice_ids.amount_total",
        "rdd_manual_invoice_ids.amount_residual",
        "rdd_manual_invoice_ids.payment_state",
        "rdd_manual_invoice_ids.matched_payment_ids",
        "rdd_manual_invoice_ids.matched_payment_ids.state",
        "rdd_manual_invoice_ids.matched_payment_ids.amount",
    )
    def _compute_rdd_payment_tracking(self):
        for order in self:
            all_invoices = (order.invoice_ids | order.rdd_manual_invoice_ids).filtered(
                lambda inv: inv.move_type == "out_invoice" and inv.state == "posted"
            )
            order.rdd_invoice_count = len(all_invoices)
            currency = order.currency_id or order.company_id.currency_id
            invoiced = 0.0
            residual = 0.0
            paid_cash = 0.0
            paid_bank = 0.0
            dates = set()

            for inv in all_invoices.sudo():
                inv_curr = inv.currency_id or currency
                inv_date = inv.invoice_date or fields.Date.context_today(order)
                if inv_curr != currency:
                    inv_total = inv_curr._convert(inv.amount_total, currency, order.company_id, inv_date)
                    inv_res = inv_curr._convert(inv.amount_residual, currency, order.company_id, inv_date)
                else:
                    inv_total = inv.amount_total
                    inv_res = inv.amount_residual
                invoiced += inv_total

                # 1. Reconciled accounting partials
                for partial in inv._get_all_reconciled_invoice_partials():
                    if partial.get("is_exchange"):
                        continue
                    aml = partial.get("aml")
                    if not aml:
                        continue
                    part_amount = partial.get("amount") or 0.0
                    part_curr = partial.get("currency") or inv_curr
                    if part_curr != currency:
                        part_amount = part_curr._convert(part_amount, currency, order.company_id, aml.date or inv_date)
                    jtype = aml.journal_id.type
                    if jtype == "cash":
                        paid_cash += part_amount
                    elif jtype == "bank":
                        paid_bank += part_amount
                    if aml.date:
                        dates.add(fields.Date.to_string(aml.date))

                # 2. Odoo 20 matched payments without journal entry (move_id=False)
                unposted_paid = 0.0
                for pay in inv.matched_payment_ids.filtered(lambda p: p.state in ("in_process", "paid") and not p.move_id):
                    pay_amount = pay.amount or 0.0
                    pay_curr = pay.currency_id or inv_curr
                    if pay_curr != currency:
                        pay_amount = pay_curr._convert(pay_amount, currency, order.company_id, pay.date or inv_date)
                    unposted_paid += pay_amount
                    jtype = pay.journal_id.type
                    if jtype == "cash":
                        paid_cash += pay_amount
                    elif jtype == "bank":
                        paid_bank += pay_amount
                    if pay.date:
                        dates.add(fields.Date.to_string(pay.date))

                residual += max(0.0, inv_res - unposted_paid)

            invoiced = currency.round(invoiced)
            residual = currency.round(residual)
            paid = currency.round(max(0.0, invoiced - residual))
            order.rdd_invoiced_amount = invoiced
            order.rdd_residual_amount = residual
            order.rdd_paid_amount = paid
            order.rdd_paid_cash = currency.round(paid_cash)
            order.rdd_paid_bank = currency.round(paid_bank)
            order.rdd_payment_dates = ", ".join(sorted(dates)) if dates else False

            if not all_invoices:
                order.rdd_payment_status = "not_invoiced"
                order.rdd_payment_percent = 0.0
            elif currency.compare_amounts(residual, 0.0) <= 0:
                order.rdd_payment_status = "paid"
                order.rdd_payment_percent = 100.0
            elif currency.compare_amounts(paid, 0.0) > 0:
                order.rdd_payment_status = "partial"
                order.rdd_payment_percent = round((paid / invoiced) * 100.0, 2) if invoiced else 0.0
            else:
                order.rdd_payment_status = "unpaid"
                order.rdd_payment_percent = 0.0

    def _compute_rdd_unapplied_partner_credit(self):
        MoveLine = self.env["account.move.line"].sudo()
        for order in self:
            partner = order.partner_id.commercial_partner_id
            if not partner or not order.company_id:
                order.rdd_unapplied_partner_credit = 0.0
                continue
            lines = MoveLine.search([
                ("parent_state", "=", "posted"),
                ("account_id.account_type", "=", "asset_receivable"),
                ("reconciled", "=", False),
                ("partner_id.commercial_partner_id", "=", partner.id),
                ("company_id", "=", order.company_id.id),
                ("amount_residual", "<", 0.0),
            ])
            total = sum(-line.amount_residual for line in lines)
            currency = order.currency_id or order.company_id.currency_id
            if order.company_id.currency_id != currency:
                total = order.company_id.currency_id._convert(
                    total, currency, order.company_id, fields.Date.context_today(order)
                )
            order.rdd_unapplied_partner_credit = currency.round(total)

    def action_view_rdd_invoices(self):
        self.ensure_one()
        invoices = (self.invoice_ids | self.rdd_manual_invoice_ids).filtered(
            lambda inv: inv.move_type in ("out_invoice", "out_refund")
        )
        action = {
            "type": "ir.actions.act_window",
            "name": _("Facturas vinculadas"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", invoices.ids)],
            "context": {"default_move_type": "out_invoice", "default_rdd_sale_order_ids": [self.id]},
        }
        if len(invoices) == 1:
            action.update({"view_mode": "form", "res_id": invoices.id})
        return action
