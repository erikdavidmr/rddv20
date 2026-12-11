import io
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz
import xlsxwriter

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import BinaryBytes


METRICS = (
    ("counted", "Efectivo contado"),
    ("to_deliver", "Preparado por entregar"),
    ("delivered", "Entregado con firma"),
    ("unverified", "Recibido por contar"),
    ("verified", "Efectivo verificado"),
    ("to_deposit", "Verificado por depositar"),
    ("reported", "Depósito reportado"),
    ("confirmed", "Depósito confirmado"),
    ("to_confirm", "Depósito por confirmar"),
    ("shortage", "Faltante por aclarar"),
    ("surplus", "Sobrante por aclarar"),
    ("recovered", "Reposición conciliada"),
)


class CashReportMetrics(models.AbstractModel):
    _name = "rdd.cash.report.metrics"
    _description = "Importes del reporte de efectivo"

    currency_id = fields.Many2one("res.currency", required=True)
    company_id = fields.Many2one("res.company", required=True, string="Empresa fiscal")
    branch_id = fields.Many2one("res.company", string="Sucursal")
    closing_date = fields.Date(string="Fecha de cierre")
    counted = fields.Monetary(string="Efectivo contado")
    to_deliver = fields.Monetary(string="Preparado por entregar")
    delivered = fields.Monetary(string="Entregado con firma")
    unverified = fields.Monetary(string="Recibido por contar")
    verified = fields.Monetary(string="Efectivo verificado")
    to_deposit = fields.Monetary(string="Verificado por depositar")
    reported = fields.Monetary(string="Depósito reportado")
    confirmed = fields.Monetary(string="Depósito confirmado")
    to_confirm = fields.Monetary(string="Depósito por confirmar")
    shortage = fields.Monetary(string="Faltante por aclarar")
    surplus = fields.Monetary(string="Sobrante por aclarar")
    recovered = fields.Monetary(string="Reposición conciliada")


class CashReport(models.TransientModel):
    _name = "rdd.cash.report"
    _description = "Reporte consolidado de control de efectivo"
    _transient_max_hours = 4

    date_from = fields.Date(string="Desde", required=True, default=lambda self: fields.Date.context_today(self) - timedelta(days=6))
    date_to = fields.Date(string="Hasta", required=True, default=fields.Date.context_today)
    company_id = fields.Many2one("res.company", string="Empresa fiscal")
    branch_id = fields.Many2one("res.company", string="Sucursal o matriz")
    allowed_branch_ids = fields.Many2many("res.company", compute="_compute_choices")
    allowed_root_ids = fields.Many2many("res.company", compute="_compute_choices")
    scope_company_ids = fields.Many2many("res.company", readonly=True)
    generated_at = fields.Datetime(string="Saldos consultados al", readonly=True)
    report_timezone = fields.Char(string="Zona horaria del cierre", readonly=True)
    branch_ids = fields.One2many("rdd.cash.report.group", "report_id", domain=[("level", "=", "branch")])
    total_ids = fields.One2many("rdd.cash.report.group", "report_id", domain=[("level", "=", "company")])
    closure_ids = fields.One2many("rdd.cash.report.closure", "report_id")
    export_file = fields.Binary(readonly=True, attachment=False)
    export_name = fields.Char(readonly=True)

    _filter_fields = frozenset({"date_from", "date_to", "company_id", "branch_id"})

    @api.depends("company_id")
    @api.depends_context("uid", "company")
    def _compute_choices(self):
        companies = self.env.companies
        for report in self:
            report.allowed_root_ids = companies.root_id
            report.allowed_branch_ids = companies.filtered(
                lambda company: not report.company_id or company.root_id == report.company_id
            )

    @api.onchange("company_id")
    def _onchange_company_id(self):
        if self.branch_id and self.company_id and self.branch_id.root_id != self.company_id:
            self.branch_id = False

    def _check_treasury(self):
        if not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
            raise AccessError(_("El reporte requiere acceso de Tesorería."))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_treasury()
        if any(set(vals) - self._filter_fields for vals in vals_list):
            raise AccessError(_("Selecciona solamente los filtros del reporte."))
        context = {key: value for key, value in self.env.context.items()
                   if not key.startswith("default_") or key[8:] in self._filter_fields}
        return super(CashReport, self.with_context(context)).create(vals_list)

    def write(self, vals):
        self._check_treasury()
        self.check_access("write")
        if set(vals) - self._filter_fields:
            raise AccessError(_("Los resultados se obtienen al generar el reporte."))
        result = super().write(vals)
        self._clear_snapshot()
        return result

    def _clear_snapshot(self):
        # Scope is the reports already checked by the caller, even for rows
        # that belong to a branch no longer active in the company selector.
        self.sudo().branch_ids.unlink()
        self.sudo().total_ids.unlink()
        self.sudo().closure_ids.unlink()
        super().write({"generated_at": False, "report_timezone": False,
                       "export_file": False, "export_name": False,
                       "scope_company_ids": [fields.Command.clear()]})

    def _companies_in_scope(self):
        self.ensure_one()
        active = self.env.companies
        if self.company_id:
            if self.company_id not in active.root_id:
                raise AccessError(_("La empresa fiscal debe corresponder a una compañía activa."))
            active = active.filtered(lambda company: company.root_id == self.company_id)
        if self.branch_id:
            if self.branch_id not in active:
                raise AccessError(_("Activa la sucursal y comprueba que corresponda a la empresa seleccionada."))
            active = self.branch_id
        return active

    def _period(self):
        self.ensure_one()
        if not self.date_from or not self.date_to or self.date_from > self.date_to:
            raise UserError(_("Escoge un periodo de fechas válido."))
        timezone = pytz.timezone(self.env.user.tz or "UTC")
        start = timezone.localize(datetime.combine(self.date_from, time.min))
        end = timezone.localize(datetime.combine(self.date_to + timedelta(days=1), time.min))
        return timezone, start.astimezone(pytz.UTC).replace(tzinfo=None), end.astimezone(pytz.UTC).replace(tzinfo=None)

    def _closures_for_report(self, companies, timezone, start, end):
        # Treasury may lack native POS access. Elevate only reads after
        # validating the company scope, and anchor every source to a closure.
        sessions = self.env["pos.session"].sudo().search([
            ("company_id", "in", companies.ids), ("state", "=", "closed"),
            ("stop_at", ">=", start), ("stop_at", "<", end),
        ], order="stop_at,id")
        envelopes = self.env["rdd.cash.envelope"].sudo().search([("session_id", "in", sessions.ids)])
        by_session = {envelope.session_id.id: envelope for envelope in envelopes}
        return [self._closure_values(session, by_session.get(session.id), timezone) for session in sessions]

    def _closure_values(self, session, envelope, timezone):
        bank_statement = session.bank_statement_id
        currency = envelope.currency_id if envelope else bank_statement.currency_id or session.company_id.currency_id
        has_cash_count = bool(bank_statement and bank_statement.currency_id == currency)
        values = {key: 0 for key, _label in METRICS}
        values.update(report_id=self.id, session_id=session.id, config_id=session.config_id.id,
                      company_id=session.company_id.root_id.id, branch_id=session.company_id.id,
                      currency_id=currency.id, closing_date=pytz.UTC.localize(session.stop_at).astimezone(timezone).date(),
                      counted=session.closing_balance if has_cash_count else 0, has_cash_count=has_cash_count,
                      envelope_id=envelope.id if envelope else False,
                      deposit_refs="", recovery_refs="")
        if not envelope:
            return values
        allocations = envelope.allocation_ids.filtered(lambda line: line.deposit_id.state in ("reported", "reviewed"))
        incidents = envelope.incident_ids
        recoveries = incidents.recovery_ids.filtered("bank_confirmed")
        # Amounts may be unrelated to the bank posting date; all are assigned
        # to the closure that supplied the envelope's cash.
        reported = sum(allocations.mapped("amount"))
        confirmed = sum(allocations.filtered(lambda line: line.deposit_id.bank_confirmed).mapped("amount"))
        values.update(
            to_deliver=envelope.declared if envelope.state == "prepared" else 0,
            delivered=envelope.declared if envelope.state in ("received", "verified") else 0,
            unverified=envelope.declared if envelope.state == "received" else 0,
            verified=envelope.verified if envelope.state == "verified" else 0,
            to_deposit=envelope.pending_deposit, reported=reported, confirmed=confirmed,
            to_confirm=reported - confirmed,
            shortage=sum(incidents.filtered(lambda issue: issue.difference > 0).mapped("balance")),
            surplus=sum(incidents.filtered(lambda issue: issue.difference < 0).mapped("balance")),
            recovered=sum(recoveries.mapped("amount")),
            deposit_refs="; ".join("%s (%s)" % (line.deposit_id.reference, line.deposit_id.deposit_date)
                                   for line in allocations),
            recovery_refs="; ".join("%s (%s)" % (item.statement_line_id.payment_ref, item.statement_line_id.date)
                                    for item in recoveries),
        )
        return {**values, **{key: currency.round(values[key]) for key, _label in METRICS}}

    def _group_values(self, closures):
        grouped = defaultdict(list)
        for row in closures:
            prefix = (row["company_id"], row["currency_id"])
            grouped[("branch", *prefix, row["branch_id"], row["closing_date"])].append(row)
            grouped[("company", *prefix, False, False)].append(row)
        result = []
        for (level, company_id, currency_id, branch_id, closing_date), rows in grouped.items():
            currency = self.env["res.currency"].browse(currency_id)
            values = {
                "report_id": self.id, "level": level, "company_id": company_id, "currency_id": currency_id,
                "branch_id": branch_id, "closing_date": closing_date, "companies_in_scope": [
                    fields.Command.set(list({row["branch_id"] for row in rows})),
                ],
                "closure_count": len(rows), "without_envelope": sum(not row["envelope_id"] for row in rows),
                "without_cash_count": sum(not row["has_cash_count"] for row in rows),
            }
            values.update({key: currency.round(sum(row[key] for row in rows)) for key, _label in METRICS})
            result.append(values)
        return result

    def action_generate(self):
        self.ensure_one()
        self._check_treasury()
        self.check_access("write")
        companies = self._companies_in_scope()
        timezone, start, end = self._period()
        closures = self._closures_for_report(companies, timezone, start, end)
        self._clear_snapshot()
        self.env["rdd.cash.report.closure"].sudo().create(closures)
        self.env["rdd.cash.report.group"].sudo().create(self._group_values(closures))
        super().write({"generated_at": fields.Datetime.now(), "report_timezone": timezone.zone,
                       "scope_company_ids": [fields.Command.set(companies.ids)]})
        return {
            "type": "ir.actions.act_window", "name": _("Reporte consolidado"),
            "res_model": self._name, "view_mode": "form", "res_id": self.id, "target": "current",
        }

    def action_export_xlsx(self):
        self.ensure_one()
        self._check_treasury()
        self.check_access("write")
        # Export the values already on screen. The report's record rule
        # also protects downloads after the active companies change.
        if not self.generated_at:
            self.action_generate()
        if self.scope_company_ids - self._companies_in_scope():
            raise AccessError(_("Activa las compañías del reporte antes de exportarlo."))
        name = "Control_efectivo_%s_%s.xlsx" % (self.date_from, self.date_to)
        content = self._build_xlsx()
        super().write({"export_file": BinaryBytes(content), "export_name": name})
        return {
            "type": "ir.actions.act_url", "target": "download",
            "url": "/rdd/cash/report/%s/excel?download=true" % self.id,
        }

    def _build_xlsx(self):
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
        title = workbook.add_format({"font_color": "white", "bg_color": "#173B64", "bold": True, "font_size": 14})
        header = workbook.add_format({"font_color": "white", "bg_color": "#087F79", "bold": True})
        number = workbook.add_format({"num_format": "#,##0.00;[Red]-#,##0.00"})
        date = workbook.add_format({"num_format": "yyyy-mm-dd"})
        company = ("Empresa fiscal", "company_id", "string")
        branch = ("Sucursal", "branch_id", "string")
        closing = ("Fecha de cierre", "closing_date", "date")
        currency = ("Moneda", "currency_id", "string")
        amounts = [(label, key, "number") for key, label in METRICS]
        counts = [("Cierres", "closure_count", "integer"), ("Sin sobre", "without_envelope", "integer"),
                  ("Sin conteo registrado", "without_cash_count", "integer")]
        types = [
            ("Por sucursal y fecha", self.branch_ids, [company, branch, closing, currency, *counts, *amounts]),
            ("Totales por empresa", self.total_ids, [company, currency, *counts, *amounts]),
            ("Detalle por cierre", self.closure_ids, [
                company, branch, closing, ("Caja", "config_id", "string"), ("Cierre", "session_id", "string"),
                ("Sobre", "envelope_id", "string"), currency, *amounts,
                ("Depósitos (referencia y fecha)", "deposit_refs", "text"),
                ("Reposiciones conciliadas (referencia y fecha)", "recovery_refs", "text"),
            ]),
        ]
        local_generated = fields.Datetime.context_timestamp(self.with_context(tz=self.report_timezone), self.generated_at)
        for label, records, columns in types:
            sheet = workbook.add_worksheet(label)
            sheet.hide_gridlines(2)
            sheet.merge_range(0, 0, 0, len(columns) - 1, "Control de efectivo RDD · " + label, title)
            sheet.merge_range(1, 0, 1, len(columns) - 1,
                              "Cierres del %s al %s · saldos al %s (%s)" % (
                                  self.date_from, self.date_to, local_generated.strftime("%Y-%m-%d %H:%M"), self.report_timezone))
            sheet.write_row(3, 0, [col[0] for col in columns], header)
            sheet.freeze_panes(4, 2)
            sheet.autofilter(3, 0, max(4, 3 + len(records)), len(columns) - 1)
            for index, (caption, _field, kind) in enumerate(columns):
                widths = {"text": 52, "string": 24, "date": 17, "number": 24, "integer": 21}
                sheet.set_column(index, index, max(len(caption) + 2, widths[kind]))
            for y, record in enumerate(records, 4):
                for x, (_caption, field, kind) in enumerate(columns):
                    value = record[field]
                    if kind == "number":
                        if field != "counted" or record._name != "rdd.cash.report.closure" or record.has_cash_count:
                            sheet.write_number(y, x, value, number)
                    elif kind == "integer":
                        sheet.write_number(y, x, value)
                    elif kind == "date":
                        sheet.write_datetime(y, x, value, date)
                    else:
                        text = value.sudo().display_name if kind == "string" and value else value
                        sheet.write_string(y, x, text or "")
        workbook.close()
        return output.getvalue()


class CashReportGroup(models.TransientModel):
    _name = "rdd.cash.report.group"
    _inherit = "rdd.cash.report.metrics"
    _description = "Totales del reporte de efectivo"
    _order = "company_id, closing_date desc, branch_id, id"

    report_id = fields.Many2one("rdd.cash.report", required=True, ondelete="cascade")
    level = fields.Selection([("branch", "Sucursal y fecha"), ("company", "Empresa")], required=True)
    companies_in_scope = fields.Many2many("res.company")
    closure_count = fields.Integer(string="Cierres")
    without_envelope = fields.Integer(string="Sin sobre")
    without_cash_count = fields.Integer(string="Sin conteo registrado")

    def action_open_closures(self):
        self.ensure_one()
        self.check_access("read")
        self.report_id._check_treasury()
        records = self.report_id.closure_ids.filtered(
            lambda row: row.company_id == self.company_id and row.currency_id == self.currency_id
            and (self.level == "company" or (row.branch_id == self.branch_id and row.closing_date == self.closing_date))
        )
        view = self.env.ref("rdd_cash_custody.cash_report_closure_list")
        return {
            "type": "ir.actions.act_window", "name": _("Detalle por cierre"),
            "res_model": "rdd.cash.report.closure", "view_mode": "list,form",
            "views": [(view.id, "list"), (False, "form")],
            "domain": [("id", "in", records.ids)], "target": "current",
        }


class CashReportClosure(models.TransientModel):
    _name = "rdd.cash.report.closure"
    _inherit = "rdd.cash.report.metrics"
    _description = "Detalle del reporte por cierre"
    _order = "closing_date desc, company_id, branch_id, session_id"

    report_id = fields.Many2one("rdd.cash.report", required=True, ondelete="cascade")
    session_id = fields.Many2one("pos.session", required=True, string="Cierre", ondelete="cascade")
    config_id = fields.Many2one("pos.config", required=True, string="Caja", ondelete="cascade")
    envelope_id = fields.Many2one("rdd.cash.envelope", string="Sobre", ondelete="set null")
    has_cash_count = fields.Boolean(string="Conteo registrado")
    deposit_refs = fields.Text(string="Depósitos (referencia y fecha)")
    recovery_refs = fields.Text(string="Reposiciones conciliadas (referencia y fecha)")

    def _open_source(self, record, title):
        self.ensure_one()
        self.check_access("read")
        self.report_id._check_treasury()
        if not record:
            raise UserError(_("Este cierre todavía no tiene un sobre asociado."))
        record.check_access("read")
        return {"type": "ir.actions.act_window", "name": title, "res_model": record._name,
                "res_id": record.id, "view_mode": "form", "target": "current"}

    def action_open_session(self):
        return self._open_source(self.session_id, _("Cierre del PDV"))

    def action_open_envelope(self):
        return self._open_source(self.envelope_id, _("Sobre"))
