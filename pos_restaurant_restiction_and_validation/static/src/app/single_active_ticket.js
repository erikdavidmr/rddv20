import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { acquireSingleTicketTab } from "./single_ticket_tab_lock";

const limitMessage = () => _t("Esta caja permite un solo ticket activo. Cobra o cancela el ticket pendiente con su autorización antes de abrir otro. Puedes seguir consultando precios con F4.");

export class SingleActiveTicketError extends Error {
    constructor() {
        super(limitMessage());
        this.name = "SingleActiveTicketError";
    }
}

registry.category("error_handlers").add("sayrax-single-active-ticket", (env, error, originalError) => {
    if (!(originalError instanceof SingleActiveTicketError)) return false;
    error.event?.preventDefault();
    env.services.dialog.add(AlertDialog, { title: _t("Un ticket activo"), body: originalError.message });
    return true;
}, { sequence: 20 });

const tabKey = () => `sayrax-pos-single-ticket:${JSON.stringify([session.db, odoo.pos_config_id])}`;

// Acquire before reading IndexedDB or reserving a device number: a waiting tab must not
// initialize a stale local snapshot or overwrite the working tab's offline changes.
patch(PosDataPlugin.prototype, {
    async _onWillStart() {
        if (odoo.single_ticket_policy === "one") await acquireSingleTicketTab(tabKey());
        return super._onWillStart(...arguments);
    },
});

patch(PosStore.prototype, {
    _singleTicketOrders() {
        if ((odoo.single_ticket_policy || this.config.active_ticket_policy) !== "one") return [];
        const devicePrefix = `${this.device.identifier}-${this.config.id}-`;
        return this.getOpenOrders().filter((order) => order.config_id?.id === this.config.id && (
            !order.isSynced || order.uuid === this.getOrder()?.uuid || order.pos_reference?.slice(2).startsWith(devicePrefix)
        ));
    },

    _showSingleTicketNotice() {
        this.dialog.add(AlertDialog, { title: _t("Un ticket activo"), body: limitMessage() });
    },

    async processServerData() {
        if ((odoo.single_ticket_policy || this.config.active_ticket_policy) === "one") {
            await acquireSingleTicketTab(tabKey());
        }
        return super.processServerData(...arguments);
    },

    closeOtherTabs() {
        // The second tab waits before POS initialization; never force the working tab out.
        if ((odoo.single_ticket_policy || this.config.active_ticket_policy) === "one") return;
        return super.closeOtherTabs(...arguments);
    },

    createNewOrder() {
        if (this._singleTicketOrders().length) throw new SingleActiveTicketError();
        return super.createNewOrder(...arguments);
    },

    addNewOrder(data = {}) {
        const pending = this._singleTicketOrders();
        if (pending.length) {
            // A navigation request may return the same order; never apply new customer/refund data.
            if (Object.values(data).some((value) => value !== null && value !== undefined && value !== false)) {
                throw new SingleActiveTicketError();
            }
            const current = pending.find((order) => order.uuid === this.getOrder()?.uuid) || pending[0];
            this.setOrder(current);
            this._showSingleTicketNotice();
            return current;
        }
        return super.addNewOrder(...arguments);
    },
});

patch(TicketScreen.prototype, {
    onClickNewOrder() {
        if (this.pos._singleTicketOrders().length) {
            this.pos._showSingleTicketNotice();
            return;
        }
        return super.onClickNewOrder(...arguments);
    },

    async onDoRefund() {
        const pending = this.pos._singleTicketOrders();
        if (pending.some((order) => !order.isEmptyOrder())) {
            this.pos._showSingleTicketNotice();
            return;
        }
        return super.onDoRefund(...arguments);
    },
});
