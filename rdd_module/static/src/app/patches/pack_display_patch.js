/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { formatCurrency } from "@web/core/currency";

function getMatchedPack(line) {
    try {
        const product = line?.product_id;
        const baseFactor =
            product?.product_tmpl_id?.uom_id?.factor || product?.uom_id?.factor || 1;
        const qty = line?.qty;
        if (!product || !qty || !line?.models?.["product.uom"]) {
            return null;
        }
        const allPackagings = line.models["product.uom"].getAll();
        const candidates = [];
        for (const pu of allPackagings) {
            if (pu.product_id?.id !== product.id || !pu.uom_id) {
                continue;
            }
            const ratio = (pu.uom_id.factor || 1) / baseFactor;
            if (ratio > 1.001) {
                candidates.push({ ratio, uomName: pu.uom_id.name });
            }
        }
        if (!candidates.length) {
            return null;
        }
        candidates.sort((a, b) => b.ratio - a.ratio);
        for (const c of candidates) {
            if (Math.abs(qty) + 1e-6 >= c.ratio) {
                const packCount = qty / c.ratio;
                const rounded = Math.round(packCount);
                if (rounded !== 0 && Math.abs(packCount - rounded) < 1e-3) {
                    return {
                        packQty: rounded,
                        ratio: c.ratio,
                        uomName: c.uomName,
                    };
                }
            }
        }
    } catch {
        return null;
    }
    return null;
}

patch(Orderline.prototype, {
    get lineScreenValues() {
        const vals = super.lineScreenValues;
        if (!vals || !this.line?.order_id) {
            return vals;
        }
        const pack = getMatchedPack(this.line);
        if (!pack) {
            return vals;
        }
        const packUnitPrice =
            pack.packQty !== 0 ? Math.abs((this.line.displayPrice || 0) / pack.packQty) : 0;
        const formattedPackPrice = this.line.currency
            ? formatCurrency(packUnitPrice, this.line.currency.id)
            : "";
        return {
            ...vals,
            name: vals.name + " (" + pack.uomName + ")",
            unitPart: String(pack.packQty),
            decimalPart: "",
            displayPriceUnit:
                formattedPackPrice && this.line.price !== 0
                    ? formattedPackPrice + " / " + pack.uomName
                    : vals.displayPriceUnit,
        };
    },
});


import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";

function getProductPackCandidates(line) {
    try {
        const product = line?.product_id;
        const baseFactor =
            product?.product_tmpl_id?.uom_id?.factor || product?.uom_id?.factor || 1;
        if (!product || !line?.models?.["product.uom"]) {
            return [];
        }
        const allPackagings = line.models["product.uom"].getAll();
        const out = [];
        for (const pu of allPackagings) {
            if (pu.product_id?.id !== product.id || !pu.uom_id) {
                continue;
            }
            const ratio = (pu.uom_id.factor || 1) / baseFactor;
            if (ratio > 1.001) {
                out.push({ ratio, uomName: pu.uom_id.name });
            }
        }
        out.sort((a, b) => a.ratio - b.ratio);
        return out;
    } catch {
        return [];
    }
}

patch(ControlButtons.prototype, {
    get selectedLinePackToggle() {
        const order = this.pos?.getOrder?.();
        const line = order?.getSelectedOrderline?.();
        if (!line) {
            return null;
        }
        const candidates = getProductPackCandidates(line);
        if (!candidates.length) {
            return null;
        }
        const matched = getMatchedPack(line);
        if (matched) {
            return {
                isPack: true,
                label: "Cambiar a Piezas",
                sub: matched.uomName,
                ratio: matched.ratio,
            };
        }
        const firstPack = candidates[0];
        return {
            isPack: false,
            label: "Paquete (" + firstPack.uomName + ")",
            sub: firstPack.uomName,
            ratio: firstPack.ratio,
        };
    },
    onToggleSelectedLinePack() {
        const order = this.pos?.getOrder?.();
        const line = order?.getSelectedOrderline?.();
        const info = this.selectedLinePackToggle;
        if (!line || !info) {
            return;
        }
        const currentQty = line.qty || 1;
        const newQty = info.isPack
            ? Math.max(1, Math.round(currentQty / info.ratio))
            : Math.round(currentQty * info.ratio);
        line.setQuantity(newQty);
        if (typeof order.recomputeOrderData === "function") {
            order.recomputeOrderData();
        }
        const product = line.product_id;
        if (product && typeof product.getPrice === "function") {
            const newPrice = product.getPrice(order.pricelist_id, newQty);
            if (typeof newPrice === "number" && !isNaN(newPrice)) {
                line.setUnitPrice(newPrice);
            }
        }
    },
});
