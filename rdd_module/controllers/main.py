from odoo import http
from odoo.http import request
from odoo.addons.point_of_sale.controllers.main import PosController


class RddPosController(PosController):
    @http.route()
    def pos_web(self, config_id=False, from_backend=False, subpath=None, **kw):
        if config_id:
            config = request.env['pos.config'].browse(int(config_id))
            config.check_access('read')
        return super().pos_web(config_id=config_id, from_backend=from_backend, subpath=subpath, **kw)
