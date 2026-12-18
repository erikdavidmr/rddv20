import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { parseFloat } from "@web/views/fields/parsers";

patch(ClosePosPopup.prototype, {
    getInitialState() {
        return { ...super.getInitialState(...arguments), rddCloseReason: "" };
    },

    hasUserAuthority() {
        // The closing RPC enforces the scoped Treasury approval.
        return this.pos.config.rdd_cash_close_control || super.hasUserAuthority(...arguments);
    },

    async registerRddCashClose(showSuccess = false) {
        if (!this.canConfirm() || !(await this.pos.pushOrdersWithClosingPopup())) {
            return false;
        }
        const payments = Object.fromEntries(
            Object.entries(this.state.payments).map(([id, { counted }]) => [id, parseFloat(counted)])
        );
        const denominations = Object.fromEntries(
            Object.entries(this.moneyDetails || {}).map(([value, quantity]) => [value, Number(quantity)])
        );
        const result = await this.pos.data.call("pos.session", "rdd_register_cash_close", [
            this.pos.session.id,
            payments,
            denominations,
            this.state.rddCloseReason,
        ]);
        if (result.pending) {
            this.dialog.add(AlertDialog, {
                title: _t("Cierre pendiente de autorización"),
                body: _t("Tesorería debe abrir esta sesión en Punto de venta y autorizar la diferencia. Después puedes cerrar con el mismo arqueo."),
            });
        } else if (showSuccess) {
            this.dialog.add(AlertDialog, {
                title: _t("Arqueo registrado"),
                body: _t("Ya puedes finalizar el cierre de caja."),
            });
        }
        return !result.pending;
    },

    async closeSession() {
        if (this.pos.config.rdd_cash_close_control && !(await this.registerRddCashClose())) {
            return;
        }
        return super.closeSession(...arguments);
    },
});
