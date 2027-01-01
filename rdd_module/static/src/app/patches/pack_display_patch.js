/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { formatCurrency } from "@web/core/currency";

function getProductPackCandidates(line) {
    try {
        const product = line?.product_id;
        const tmpl = product?.product_tmpl_id;
        const baseFactor = tmpl?.uom_id?.factor || product?.uom_id?.factor || 1;
        if (!product) {
            return [];
        }
        const byRatio = new Map();
        const addUom = (uom) => {
            if (!uom) return;
            const ratio = (uom.factor || 1) / baseFactor;
            if (ratio > 1.001) {
                const key = Math.round(ratio * 1000);
                if (!byRatio.has(key)) {
                    byRatio.set(key, { ratio, uomName: uom.name, uomId: uom.id });
                }
            }
        };

        // 1) Barcoded packagings (product.uom)
        if (line?.models?.["product.uom"]) {
            for (const pu of line.models["product.uom"].getAll()) {
                if (pu.product_id?.id === product.id && pu.uom_id) {
                    addUom(pu.uom_id);
                }
            }
        }
        // 2) All template packagings (product.template.uom_ids)
        const tmplUoms = tmpl?.uom_ids || [];
        for (const u of tmplUoms) {
            addUom(u);
        }

        const out = Array.from(byRatio.values());
        out.sort((a, b) => a.ratio - b.ratio);
        return out;
    } catch {
        return [];
    }
}

function getMatchedPack(line) {
    try {
        const qty = line?.qty;
        if (!qty) {
            return null;
        }
        const candidates = getProductPackCandidates(line);
        if (!candidates.length) {
            return null;
        }
        // If line explicitly chose a pack ratio, prefer it when qty is an exact multiple
        if (line._rddPackRatio && line._rddPackRatio > 1.001) {
            const preferred = candidates.find(
                (c) => Math.abs(c.ratio - line._rddPackRatio) < 1e-3
            );
            if (preferred && Math.abs(qty) + 1e-6 >= preferred.ratio) {
                const packCount = qty / preferred.ratio;
                const rounded = Math.round(packCount);
                if (rounded !== 0 && Math.abs(packCount - rounded) < 1e-3) {
                    return {
                        packQty: rounded,
                        ratio: preferred.ratio,
                        uomName: preferred.uomName,
                    };
                }
            }
        }
        // Otherwise match largest exact multiple (descending)
        const desc = [...candidates].sort((a, b) => b.ratio - a.ratio);
        for (const c of desc) {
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

patch(OrderSummary.prototype, {
    _setValue(val) {
        const { numpadMode } = this.pos;
        const selectedLine = this.currentOrder?.getSelectedOrderline?.();
        if (
            selectedLine &&
            numpadMode === "quantity" &&
            val !== "remove" &&
            val !== "" &&
            !selectedLine.combo_parent_id
        ) {
            const matched = getMatchedPack(selectedLine);
            const activeRatio = selectedLine._rddPackRatio || (matched ? matched.ratio : null);
            const num = typeof val === "number" ? val : parseFloat(val);
            if (activeRatio && activeRatio > 1.001 && !isNaN(num) && num !== 0) {
                selectedLine._rddPackRatio = activeRatio;
                const scaled = Math.round(num * activeRatio * 1000) / 1000;
                return super._setValue(scaled);
            }
        }
        return super._setValue(val);
    },
});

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
        if (!matched) {
            const next = candidates[0];
            return {
                isPack: false,
                label: "Cambiar a " + next.uomName,
                currentRatio: 1,
                nextRatio: next.ratio,
            };
        }
        // Find next packaging in cycle: Paquete -> Caja -> Piezas
        const idx = candidates.findIndex((c) => Math.abs(c.ratio - matched.ratio) < 1e-3);
        if (idx >= 0 && idx + 1 < candidates.length) {
            const next = candidates[idx + 1];
            return {
                isPack: true,
                label: "Cambiar a " + next.uomName,
                currentRatio: matched.ratio,
                nextRatio: next.ratio,
            };
        }
        return {
            isPack: true,
            label: "Cambiar a Piezas",
            currentRatio: matched.ratio,
            nextRatio: 1,
        };
    },
    onToggleSelectedLinePack() {
        const order = this.pos?.getOrder?.();
        const line = order?.getSelectedOrderline?.();
        const info = this.selectedLinePackToggle;
        if (!line || !info) {
            return;
        }
        const currentLogicalQty = Math.max(1, Math.round((line.qty || 1) / info.currentRatio));
        const newQty = Math.round(currentLogicalQty * info.nextRatio);
        line._rddPackRatio = info.nextRatio > 1.001 ? info.nextRatio : null;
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
