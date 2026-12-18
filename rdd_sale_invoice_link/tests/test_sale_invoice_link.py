from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "rdd_sale_invoice_link")
class TestSaleInvoiceLink(TransactionCase):
    def test_manual_invoice_link_lock_and_cxc_tracking(self):
        company = self.env.company
        partner = self.env["res.partner"].create({"name": "Cliente QA CxC"})
        product = self.env["product.product"].create({
            "name": "Producto QA CxC",
            "list_price": 100.0,
            "taxes_id": [Command.clear()],
        })
        sale_journal = self.env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "sale")], limit=1
        )
        cash_journal = self.env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "cash")], limit=1
        )
        bank_journal = self.env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "bank")], limit=1
        )
        self.assertTrue(sale_journal and cash_journal and bank_journal)
        sale_journal.rdd_require_sale_order = True

        order = self.env["sale.order"].create({
            "partner_id": partner.id,
            "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 1, "price_unit": 100.0})],
        })
        order.action_confirm()
        self.assertEqual(order.rdd_payment_status, "not_invoiced")

        invoice = self.env["account.move"].create({
            "move_type": "out_invoice",
            "partner_id": partner.id,
            "journal_id": sale_journal.id,
            "invoice_line_ids": [Command.create({
                "product_id": product.id, "quantity": 1, "price_unit": 100.0, "tax_ids": [Command.clear()],
            })],
        })
        with self.assertRaises(UserError), self.env.cr.savepoint():
            invoice.action_post()

        invoice.write({"rdd_sale_order_ids": [Command.link(order.id)]})
        invoice.action_post()
        order.invalidate_recordset()
        self.assertEqual(order.rdd_invoice_count, 1)
        self.assertEqual(order.rdd_invoiced_amount, 100.0)
        self.assertEqual(order.rdd_residual_amount, 100.0)
        self.assertEqual(order.rdd_payment_status, "unpaid")

        # Partial payment in cash (40)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({
            "journal_id": cash_journal.id,
            "amount": 40.0,
            "payment_date": fields.Date.context_today(order),
        }).action_create_payments()
        order.invalidate_recordset()
        self.assertEqual(order.rdd_paid_cash, 40.0)
        self.assertEqual(order.rdd_paid_amount, 40.0)
        self.assertEqual(order.rdd_residual_amount, 60.0)
        self.assertEqual(order.rdd_payment_status, "partial")
        self.assertEqual(order.rdd_payment_percent, 40.0)

        # Remaining payment in bank (60)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({
            "journal_id": bank_journal.id,
            "amount": 60.0,
            "payment_date": fields.Date.context_today(order),
        }).action_create_payments()
        order.invalidate_recordset()
        self.assertEqual(order.rdd_paid_bank, 60.0)
        self.assertEqual(order.rdd_paid_amount, 100.0)
        self.assertEqual(order.rdd_residual_amount, 0.0)
        self.assertEqual(order.rdd_payment_status, "paid")
        self.assertEqual(order.rdd_payment_percent, 100.0)
        self.assertTrue(order.rdd_payment_dates)
