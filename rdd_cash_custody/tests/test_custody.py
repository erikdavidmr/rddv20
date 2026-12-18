import logging

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install", "rdd_cash_custody")
class TestCashCustody(TransactionCase):
    def test_clone_cash_route(self):
        company = self.env["res.company"]
        san_juan = company.search([("name", "ilike", "san juan"), ("parent_id", "!=", False)], limit=1)
        islas = company.search([("name", "ilike", "islas"), ("parent_id", "!=", False)], limit=1)
        self.assertTrue(san_juan and islas, "Run on the RDD clone with the San Juan and Islas branches")
        self.assertEqual(san_juan.root_id, islas.root_id)
        root = san_juan.root_id
        env = self.env(context=dict(self.env.context, allowed_company_ids=[root.id, san_juan.id, islas.id]))
        env.user.write({"group_ids": [Command.link(env.ref("rdd_cash_custody.group_cash_reviewer").id),
                                      Command.link(env.ref("account.group_account_user").id)]})
        envelope_model = env["rdd.cash.envelope"]
        operator = env.ref("rdd_cash_custody.group_cash_operator")
        courier = env["res.users"].create({"name": "QA Mensajería", "login": "qa_cash_courier",
            "company_id": root.id, "company_ids": [Command.set([root.id, san_juan.id, islas.id])],
            "group_ids": [Command.set(operator.ids)]})
        accountant = env["res.users"].create({"name": "QA Tesorería", "login": "qa_cash_accountant",
            "company_id": root.id, "company_ids": [Command.set([root.id, san_juan.id, islas.id])],
            "group_ids": [Command.set([
                env.ref("rdd_cash_custody.group_cash_reviewer").id, env.ref("account.group_account_user").id,
            ])]})
        unrelated = env["res.users"].create({"name": "QA Operación Islas", "login": "qa_cash_other",
            "company_id": islas.id, "company_ids": [Command.set(islas.ids)],
            "group_ids": [Command.set(operator.ids)]})
        self.assertFalse(courier.has_group("account.group_account_user"))
        accounts = env["account.account"].with_company(root)
        journal_model = env["account.journal"].with_company(root)
        bank = journal_model.search([("company_id", "=", root.id), ("type", "=", "bank"),
                                     ("default_account_id", "!=", False), ("suspense_account_id", "!=", False)], limit=1)
        self.assertTrue(bank, "The clone needs a bank journal on the root company")
        clearing = accounts.create({"name": "QA cash in transit", "code": "QA96200",
                                    "account_type": "asset_current", "reconcile": True,
                                    "company_ids": [Command.set(root.ids)]})
        proof = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jYRkAAAAASUVORK5CYII="
        envelopes = envelope_model
        for branch, expected, counted, actual in [(san_juan, 10000, 9970, 9420), (islas, 8000, 8000, 7500)]:
            branch_env = env(context=dict(env.context, allowed_company_ids=[branch.id, root.id]))
            base_config = branch_env["pos.config"].search([("company_id", "=", branch.id)], limit=1)
            self.assertTrue(base_config)
            base_cash = branch_env["account.journal"].search(
                [("company_id", "parent_of", branch.id), ("type", "=", "cash"),
                 ("profit_account_id", "!=", False), ("loss_account_id", "!=", False)], limit=1)
            self.assertTrue(base_cash)
            cash = branch_env["account.journal"].create({
                "name": "QA salida " + branch.name, "code": "QC" + str(branch.id),
                "type": "cash", "company_id": branch.id,
                "profit_account_id": base_cash.profit_account_id.id,
                "loss_account_id": base_cash.loss_account_id.id,
            })
            cash_method = branch_env["pos.payment.method"].create({
                "name": "QA efectivo", "type": "cash", "journal_id": cash.id,
            })
            config = base_config.copy({
                "name": "QA entrega " + branch.name, "payment_method_ids": [Command.set(cash_method.ids)],
                "fast_payment_method_ids": [Command.clear()],
                "rdd_cash_transit_account_id": clearing.id,
            })
            session = branch_env["pos.session"].create({"config_id": config.id})
            session.set_opening_control(counted, "Saldo inicial de prueba")
            session._handle_cash_statement_entries({str(cash_method.id): counted})
            session.write({"state": "closed", "stop_at": fields.Datetime.now()})
            self.assertEqual(session.closing_balance, counted)
            env.flush_all()
            cash.invalidate_recordset(["current_statement_balance", "has_statement_lines"])
            self.assertEqual(config._get_opening_balance(), counted)
            envelope = envelope_model.create({"session_id": session.id, "expected": expected, "counted": counted,
                "retained": 500, "seal": "QA-" + str(branch.id), "courier_id": courier.id,
                "closing_note": "QA diferencia autorizada", "closing_evidence": proof})
            envelope.action_prepare()
            next_session = branch_env["pos.session"].create({"config_id": config.id})
            with self.assertRaises(UserError), env.cr.savepoint():
                next_session.set_opening_control(500, "La entrega sigue pendiente")
            self.assertEqual(next_session.state, "opening_control")
            courier_envelope = envelope.with_user(courier)
            with self.assertRaises(AccessError):
                envelope.action_receive()
            with self.assertRaises(UserError):
                courier_envelope.action_receive()
            self.assertFalse(envelope.cash_out_line_id)
            courier_envelope.write({"receipt_signature": proof, "seal_intact": True})
            with self.assertRaises(UserError), env.cr.savepoint():
                env["account.bank.statement.line"].with_env(branch_env).create({
                    "journal_id": cash.id, "amount": -1, "payment_ref": "QA saldo alterado",
                    "counterpart_account_id": clearing.id,
                })
                courier_envelope.action_receive()
            self.assertFalse(envelope.cash_out_line_id)
            self.assertEqual(envelope.state, "prepared")
            courier_envelope.action_receive()
            outgoing = envelope.cash_out_line_id
            self.assertTrue(outgoing)
            self.assertEqual(outgoing.amount, -(counted - 500))
            self.assertEqual(outgoing.move_id.state, "posted")
            self.assertEqual(outgoing.line_ids.filtered(lambda line: line.account_id == clearing).debit, counted - 500)
            self.assertEqual(outgoing.line_ids.filtered(lambda line: line.account_id == cash.default_account_id).credit, counted - 500)
            courier_envelope.action_receive()
            self.assertEqual(envelope.cash_out_line_id, outgoing)
            self.assertEqual(env["account.bank.statement.line"].search_count([
                ("pos_session_id", "=", session.id), ("amount", "=", -(counted - 500)),
            ]), 1)
            self.assertEqual(session.closing_balance, counted)
            cash.invalidate_recordset(["current_statement_balance", "has_statement_lines"])
            self.assertEqual(config._get_opening_balance(), 500)
            pos_payload = config._load_pos_data_read(config, config)
            self.assertEqual(pos_payload[0]["_last_opening_balance"], 500)
            next_session.set_opening_control(500, "Solo fondo retenido")
            self.assertEqual(next_session.opening_balance, 500)
            self.assertEqual(next_session.closing_balance, 500)
            self.assertFalse(next_session.bank_statement_line_ids)
            _logger.info("QA %s: cierre=%s, salida=%s, apertura PDV=%s, sin ajuste de apertura",
                         branch.name, counted, outgoing.amount, next_session.opening_balance)
            self.assertEqual(envelope.received_by_id, courier)
            self.assertEqual(envelope.state, "received")
            with self.assertRaises(UserError):
                envelope.write({"counted": 1})
            courier_envelope.write({"verified": actual, "verification_note": "Conteo QA", "verification_evidence": proof})
            courier_envelope.action_verify()
            envelopes |= envelope
        sj, isl = envelopes
        self.assertEqual(sj.declared, 9470)
        self.assertEqual(set(sj.incident_ids.mapped("amount")), {30, 50})
        self.assertFalse(isl.incident_ids)
        with self.assertRaises(AccessError):
            sj.with_user(unrelated).with_context(allowed_company_ids=[islas.id]).check_access("read")
        deposit = env["rdd.cash.deposit"].with_user(courier).create({
            "company_id": root.id, "journal_id": bank.id, "amount": 16500, "reference": "QA-DEP-01",
            "evidence": proof, "line_ids": [Command.create({"envelope_id": sj.id, "amount": 9000}),
                                          Command.create({"envelope_id": isl.id, "amount": 7500})],
        })
        deposit.action_report()
        self.assertEqual(sj.pending_deposit, 420)
        self.assertEqual(isl.pending_deposit, 0)
        with self.assertRaises(AccessError):
            deposit.action_validate()
        deposit = deposit.with_user(accountant)
        self.assertFalse(deposit.env.su)
        with self.assertRaises(UserError):
            deposit.action_validate()
        statement_model = env["account.bank.statement.line"].with_company(root)
        wrong_statement = statement_model.create({
            "journal_id": bank.id, "amount": 16499, "payment_ref": "QA-DEP-DIFERENCIA",
        })
        statement = statement_model.create({
            "journal_id": bank.id, "amount": 16500, "payment_ref": "QA-DEP-01",
        })
        deposit.action_review()
        deposit.write({"statement_line_id": wrong_statement.id})
        with self.assertRaises(UserError):
            deposit.action_validate()
        self.assertFalse(wrong_statement.is_reconciled)
        self.assertFalse(statement.is_reconciled)
        deposit.write({"statement_line_id": statement.id})
        self.assertFalse(statement.is_reconciled)
        deposit.action_validate()
        deposit.action_validate()
        self.assertTrue(statement.is_reconciled)
        self.assertTrue(deposit.bank_confirmed)
        liquidity, suspense, credits = statement._seek_for_lines()
        self.assertEqual(liquidity.debit, 16500)
        self.assertFalse(suspense)
        self.assertEqual(sorted(credits.mapped("credit")), [7500, 9000])
        sj_transit = sj.cash_out_line_id.line_ids.filtered(lambda line: line.account_id == clearing)
        islas_transit = isl.cash_out_line_id.line_ids.filtered(lambda line: line.account_id == clearing)
        self.assertEqual(sj_transit.amount_residual, 470)
        self.assertEqual(islas_transit.amount_residual, 0)
        self.assertEqual(len(sj_transit.matched_credit_ids), 1)
        self.assertEqual(len(islas_transit.matched_credit_ids), 1)
        self.assertEqual(sj.incident_ids.filtered(lambda incident: incident.kind == "envelope").state, "reported")
        self.assertEqual(sum(sj.incident_ids.mapped("balance")), 80)
        self.assertFalse(isl.incident_ids)
        self.assertEqual(sj.pending_deposit, 420)
        _logger.info("QA depósito: San Juan aplicado=9000, Islas aplicado=7500, banco=16500, "
                     "tránsito San Juan=470 y faltantes abiertos=80")
        statement.with_user(accountant).action_undo_reconciliation()
        self.assertFalse(deposit.bank_confirmed)
        self.assertEqual(sj_transit.amount_residual, 9470)
        self.assertEqual(sj.pending_deposit, 420)
        deposit.action_validate()
        self.assertTrue(deposit.bank_confirmed)
        self.assertEqual(sj_transit.amount_residual, 470)
        self.assertEqual(sum(sj.incident_ids.mapped("balance")), 80)

        remaining_deposit = env["rdd.cash.deposit"].with_user(courier).create({
            "company_id": root.id, "journal_id": bank.id, "amount": 420, "reference": "QA-DEP-02",
            "evidence": proof, "line_ids": [Command.create({"envelope_id": sj.id, "amount": 420})],
        })
        remaining_deposit.action_report()
        remaining_deposit = remaining_deposit.with_user(accountant)
        remaining_deposit.action_review()
        remaining_statement = statement_model.create({
            "journal_id": bank.id, "amount": 420, "payment_ref": "QA-DEP-02",
        })
        remaining_deposit.write({"statement_line_id": remaining_statement.id})
        remaining_deposit.action_validate()
        self.assertTrue(remaining_deposit.bank_confirmed)
        self.assertTrue(deposit.bank_confirmed)
        self.assertEqual(sj.pending_deposit, 0)
        self.assertEqual(sj_transit.amount_residual, 50)
        self.assertEqual(sum(sj.incident_ids.mapped("balance")), 80)
        _logger.info("QA segundo depósito: banco=420, pendientes por depositar=0, "
                     "tránsito San Juan=50 y faltantes abiertos=80")

        shortage = sj.incident_ids.filtered(lambda incident: incident.kind == "envelope").with_user(accountant)
        shortage.action_review()
        recovery_model = env["rdd.cash.recovery"].with_user(accountant)
        first_bank = statement_model.create({"journal_id": bank.id, "amount": 20, "payment_ref": "QA-REP-20"})
        first = recovery_model.create({
            "incident_id": shortage.id, "statement_line_id": first_bank.id, "amount": 20, "evidence": proof,
        })
        self.assertEqual(shortage.balance, 50)
        self.assertEqual(shortage.state, "recovery")
        with self.assertRaises(UserError):
            shortage.action_resolve()
        first.action_reconcile()
        first.action_reconcile()
        self.assertTrue(first.bank_confirmed)
        self.assertEqual(shortage.balance, 30)
        self.assertEqual(shortage.state, "recovery")
        self.assertEqual(sj_transit.amount_residual, 30)
        self.assertEqual(first_bank._seek_for_lines()[0].debit, 20)
        self.assertEqual(first_bank._seek_for_lines()[2].credit, 20)
        excessive_bank = statement_model.create({"journal_id": bank.id, "amount": 31, "payment_ref": "QA-REP-31"})
        with self.assertRaises(UserError):
            recovery_model.create({
                "incident_id": shortage.id, "statement_line_id": excessive_bank.id, "amount": 31, "evidence": proof,
            })
        second_bank = statement_model.create({"journal_id": bank.id, "amount": 30, "payment_ref": "QA-REP-30"})
        second = recovery_model.create({
            "incident_id": shortage.id, "statement_line_id": second_bank.id, "amount": 30, "evidence": proof,
        })
        self.assertEqual(shortage.balance, 30)
        self.assertEqual(shortage.state, "recovery")
        second.action_reconcile()
        self.assertTrue(second.bank_confirmed)
        self.assertEqual(shortage.balance, 0)
        self.assertEqual(shortage.state, "resolved")
        self.assertEqual(sj_transit.amount_residual, 0)
        self.assertEqual(sj.incident_ids.filtered(lambda case: case.kind == "closing").balance, 30)
        self.assertEqual(sj.pending_deposit, 0)
        _logger.info("QA reposición: 20 conciliados dejan faltante abierto de 30; otros 30 cierran el caso.")
        second_bank.with_user(accountant).action_undo_reconciliation()
        self.assertFalse(second.bank_confirmed)
        self.assertEqual(shortage.balance, 30)
        self.assertEqual(shortage.state, "recovery")
        second.action_reconcile()
        self.assertEqual(shortage.state, "resolved")
        self.assertEqual(shortage.balance, 0)

        # The consolidated report allocates the bank credit to the original
        # closures and keeps cash pending separate from shortage cases.
        self._assert_consolidated_report(env, accountant, courier, root, san_juan, islas, sj, isl)

        # Direct cash receipt closes a closing shortage without payroll integration.
        closing_shortage = sj.incident_ids.filtered(lambda case: case.kind == "closing").with_user(courier)
        self.assertEqual(closing_shortage.state, "reported")
        self.assertEqual(closing_shortage.balance, 30)
        closing_shortage.write({
            "cash_received_amount": 30,
            "cash_received_date": fields.Date.context_today(closing_shortage),
            "cash_received_from": "Cajera QA",
            "cash_received_note": "Entrega directa en efectivo",
        })
        closing_shortage.action_register_cash_received()
        self.assertTrue(closing_shortage.cash_received)
        self.assertEqual(closing_shortage.cash_received_by_id, courier)
        self.assertEqual(closing_shortage.state, "resolved")
        self.assertEqual(closing_shortage.balance, 0)

        # Payment method auth-code lock rejects positive card payments without transaction_id.
        card_method = env["pos.payment.method"].with_company(san_juan).create({
            "name": "QA Tarjeta", "type": "bank", "journal_id": bank.id, "rdd_require_auth_code": True,
        })
        self.assertIn("rdd_require_auth_code", card_method._load_pos_data_fields(sj.session_id.config_id))
        order = env["pos.order"].with_company(san_juan).create({
            "session_id": sj.session_id.id, "amount_tax": 0, "amount_total": 100,
            "amount_paid": 100, "amount_return": 0,
        })
        with self.assertRaises(UserError), env.cr.savepoint():
            env["pos.payment"].with_company(san_juan).create({
                "pos_order_id": order.id, "payment_method_id": card_method.id, "amount": 100,
            })
        payment = env["pos.payment"].with_company(san_juan).create({
            "pos_order_id": order.id, "payment_method_id": card_method.id, "amount": 100,
            "transaction_id": "AUT-998877",
        })
        self.assertEqual(payment.transaction_id, "AUT-998877")

    def _assert_consolidated_report(self, env, accountant, courier, root, san_juan, islas, sj, isl):
        from io import BytesIO
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET

        day = fields.Datetime.context_timestamp(sj.with_user(accountant), sj.session_id.stop_at).date()
        Report = env["rdd.cash.report"].with_user(accountant)
        report = Report.create({"date_from": day, "date_to": day, "company_id": root.id})
        report.action_generate()
        detail = report.closure_ids
        sj_row = detail.filtered(lambda row: row.session_id == sj.session_id)
        islas_row = detail.filtered(lambda row: row.session_id == isl.session_id)
        self.assertEqual(len(sj_row), 1)
        self.assertEqual(len(islas_row), 1)
        self.assertEqual([sj_row.counted, sj_row.delivered, sj_row.verified], [9970, 9470, 9420])
        self.assertEqual([sj_row.reported, sj_row.confirmed, sj_row.to_deposit, sj_row.shortage], [9420, 9420, 0, 30])
        self.assertEqual(sj_row.recovered, 50)
        self.assertEqual(islas_row.confirmed, 7500)
        self.assertEqual(islas_row.shortage, 0)
        summary = report.branch_ids.filtered(lambda row: row.branch_id == san_juan and row.closing_date == day)
        total = report.total_ids.filtered(lambda row: row.company_id == root)
        self.assertEqual(len(summary), 1)
        self.assertEqual(len(total), 1)
        self.assertEqual(summary.confirmed, sum(detail.filtered(lambda row: row.branch_id == san_juan).mapped("confirmed")))
        self.assertEqual(total.confirmed, sum(detail.mapped("confirmed")))
        self.assertIn(sj_row.id, summary.action_open_closures()["domain"][0][2])
        self.assertIn(sj.session_id.name, sj_row.session_id.display_name)
        self.assertIn("QA-DEP-01", sj_row.deposit_refs)
        self.assertIn("QA-REP-30", sj_row.recovery_refs)

        action = report.action_export_xlsx()
        self.assertIn("download=true", action["url"])
        with ZipFile(BytesIO(report.export_file.content)) as book:
            ns = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            workbook = ET.fromstring(book.read("xl/workbook.xml"))
            self.assertEqual([sheet.attrib["name"] for sheet in workbook.findall(".//x:sheet", ns)],
                             ["Por sucursal y fecha", "Totales por empresa", "Detalle por cierre"])
            self.assertIn(b"QA-DEP-01", book.read("xl/sharedStrings.xml"))
            self.assertIn(b"9420", book.read("xl/worksheets/sheet3.xml"))
        with self.assertRaises(AccessError):
            report.with_user(courier).action_generate()

        with self.assertRaises(AccessError):
            report.with_context(allowed_company_ids=[root.id, san_juan.id]).check_access("read")
        report.write({"branch_id": islas.id})
        self.assertFalse(report.closure_ids)
        report.action_generate()
        self.assertTrue(report.closure_ids)
        self.assertEqual(report.closure_ids.branch_id, islas)
        restricted = Report.with_context(allowed_company_ids=[root.id, san_juan.id]).create({
            "date_from": day, "date_to": day, "company_id": root.id,
        })
        restricted.action_generate()
        self.assertEqual(restricted.closure_ids.branch_id, san_juan)
