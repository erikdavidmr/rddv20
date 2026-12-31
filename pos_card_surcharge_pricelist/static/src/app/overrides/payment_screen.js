import { patch } from "@web/core/utils/patch";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { _t } from "@web/core/l10n/translation";
import { isCardPaymentMethod, findCardPricelist, findCashPricelist } from "@pos_card_surcharge_pricelist/app/utils/card_pricelist_utils";

function isCardPl(pl) {
    return Boolean(pl && (pl.is_special_td || (pl.name || "").includes("2.0")));
}

patch(PaymentScreen.prototype, {
    async addNewPaymentLine(paymentMethod, args = {}) {
        if (this.pos?.config?.enable_card_surcharge && this.currentOrder) {
            const currentOrder = this.currentOrder;
            const isCard = isCardPaymentMethod(paymentMethod);
            const notification = this.notification || this.pos?.notification;

            if (isCard) {
                const basePl = currentOrder.base_cash_pricelist_id
                    || findCashPricelist(this.pos, currentOrder.pricelist_id)
                    || currentOrder.pricelist_id
                    || this.pos?.config?.pricelist_id;
                if (!currentOrder.base_cash_pricelist_id && basePl && !isCardPl(basePl)) {
                    currentOrder.base_cash_pricelist_id = basePl;
                }
                const cardPricelist = findCardPricelist(this.pos, basePl, paymentMethod);
                if (cardPricelist && currentOrder.pricelist_id?.id !== cardPricelist.id) {
                    currentOrder.setPricelist(cardPricelist);
                    if (notification?.add) {
                        notification.add(
                            _t("Tarifa con tarjeta (+2%) aplicada: %s", cardPricelist.name),
                            { type: "info" }
                        );
                    }
                }
            } else {
                // Efectivo / Transferencia / Vales: si no hay pagos con tarjeta y el pedido está en 2.0, bajar a tarifa de efectivo
                const hasCardPayment = this.paymentLines?.some?.((line) => isCardPaymentMethod(line.payment_method_id));
                if (!hasCardPayment && isCardPl(currentOrder.pricelist_id)) {
                    const cashPl = currentOrder.base_cash_pricelist_id || findCashPricelist(this.pos, currentOrder.pricelist_id);
                    if (cashPl && currentOrder.pricelist_id?.id !== cashPl.id) {
                        currentOrder.base_cash_pricelist_id = cashPl;
                        currentOrder.setPricelist(cashPl);
                        if (notification?.add) {
                            notification.add(
                                _t("Tarifa en efectivo aplicada (sin +2%): %s", cashPl.name),
                                { type: "info" }
                            );
                        }
                    }
                }
            }
        }

        return super.addNewPaymentLine(...arguments);
    },

    deletePaymentLine(uuid) {
        super.deletePaymentLine(...arguments);

        if (this.pos?.config?.enable_card_surcharge && this.currentOrder) {
            const currentOrder = this.currentOrder;
            const lines = this.paymentLines || [];
            const hasCardPayment = lines.some((line) => isCardPaymentMethod(line.payment_method_id));
            const notification = this.notification || this.pos?.notification;

            if (lines.length === 0) {
                // Sin líneas de pago: restaurar la tarifa predeterminada de la caja (2.0 si aplica)
                const defaultPl = this.pos?.config?.pricelist_id;
                if (defaultPl && currentOrder.pricelist_id?.id !== defaultPl.id) {
                    currentOrder.setPricelist(defaultPl);
                    if (notification?.add) {
                        notification.add(
                            _t("Tarifa predeterminada restaurada: %s", defaultPl.name),
                            { type: "info" }
                        );
                    }
                }
            } else if (!hasCardPayment && isCardPl(currentOrder.pricelist_id)) {
                const cashPl = currentOrder.base_cash_pricelist_id || findCashPricelist(this.pos, currentOrder.pricelist_id);
                if (cashPl && currentOrder.pricelist_id?.id !== cashPl.id) {
                    currentOrder.base_cash_pricelist_id = cashPl;
                    currentOrder.setPricelist(cashPl);
                    if (notification?.add) {
                        notification.add(
                            _t("Tarifa de efectivo restaurada: %s", cashPl.name),
                            { type: "info" }
                        );
                    }
                }
            }
        }
    },
});
