from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request


class CashReportDownload(http.Controller):

    @http.route("/rdd/cash/report/<int:report_id>/excel", type="http", auth="user", methods=["GET"], readonly=True)
    def download_cash_report(self, report_id, **kwargs):
        cookie = request.httprequest.cookies.get("cids", "")
        try:
            company_ids = [int(value) for value in cookie.replace(",", "-").split("-") if value]
            report = request.env["rdd.cash.report"].with_context(allowed_company_ids=company_ids).browse(report_id)
            report._check_treasury()
            report.check_access("read")
            if not report.exists() or not report.export_file:
                raise request.not_found()
            stream = report.env["ir.binary"]._get_stream_from(
                report, "export_file", filename_field="export_name",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        except (AccessError, ValueError):
            raise request.not_found() from None
        return stream.get_response(as_attachment=True)
