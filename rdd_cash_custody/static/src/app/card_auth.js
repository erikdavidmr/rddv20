import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(OrderPaymentValidation.prototype, {
    async askBeforeValidation() {
        if ((await super.askBeforeValidation(...arguments)) === false) {
            return false;
        }
        for (const line of this.paymentLines) {
            if (line.amount > 0 && line.payment_method_id?.rdd_require_auth_code) {
                const existing = (line.transaction_id || "").trim();
                if (existing) {
                    continue;
                }
                const code = await makeAwaitable(this.pos.dialog, TextInputPopup, {
                    title: _t("Número de autorización requerido"),
                    placeholder: _t(
                        "Ingresa el número de autorización de %s",
                        line.payment_method_id.name
                    ),
                    startingValue: existing,
                });
                const cleaned = (code || "").trim();
                if (!cleaned) {
                    this.pos.dialog.add(AlertDialog, {
                        title: _t("Autorización bancaria obligatoria"),
                        body: _t(
                            "Debes capturar el número de autorización bancaria para validar el pago con %s. Si el cliente no pagó con tarjeta, elimina esta línea y cobra con otra forma de pago.",
                            line.payment_method_id.name
                        ),
                    });
                    return false;
                }
                line.transaction_id = cleaned;
                line.payment_method_authcode = cleaned;
            }
        }
        return true;
    },
});
