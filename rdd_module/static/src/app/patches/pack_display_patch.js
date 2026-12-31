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
