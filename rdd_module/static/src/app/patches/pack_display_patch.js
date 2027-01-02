/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { formatCurrency } from "@web/core/currency";
import { GeneratePrinterData } from "@point_of_sale/app/utils/printer/generate_printer_data";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";

function getProductPackCandidates(line) {
    try {
        const product = line?.product_id;
        const tmpl = product?.product_tmpl_id;
        const baseFactor = tmpl?.uom_id?.factor || product?.uom_id?.factor || 1;
        if (!product) {
            return [];
        }
        const byRatio = new Map();
        const addUom = (uomOrId) => {
            const uom =
                typeof uomOrId === "number"
                    ? line?.models?.["uom.uom"]?.get(uomOrId)
                    : uomOrId;
            if (!uom) return;
            const ratio = (uom.factor || 1) / baseFactor;
            if (ratio > 1.001) {
                const key = Math.round(ratio * 1000);
                if (!byRatio.has(key)) {
                    byRatio.set(key, { ratio, uomName: uom.name, uomId: uom.id });
                }
            }
        };

        if (line?.models?.["product.uom"]) {
            for (const pu of line.models["product.uom"].getAll()) {
                if (pu.product_id?.id === product.id && pu.uom_id) {
                    addUom(pu.uom_id);
                }
            }
        }
        const tmplUoms = [
            ...(tmpl?.uom_ids || []),
            ...(tmpl?.raw?.uom_ids || []),
            ...(tmpl?._rddCachedUomIds || []),
            ...(product?.raw?.uom_ids || []),
        ];
        for (const u of tmplUoms) {
            addUom(u);
        }
        if (line?._rddPackRatio > 1.001 && line?._rddPackName) {
            const key = Math.round(line._rddPackRatio * 1000);
            if (!byRatio.has(key)) {
                byRatio.set(key, {
                    ratio: line._rddPackRatio,
                    uomName: line._rddPackName,
                    uomId: line._rddPackUomId || key,
                });
            }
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

function applyPresentationToLine(order, line, currentRatio, targetRatio) {
    const currentLogicalQty = Math.max(1, Math.round((line.qty || 1) / currentRatio));
    const newQty = Math.round(currentLogicalQty * targetRatio * 1000) / 1000;
    line._rddPackRatio = targetRatio > 1.001 ? targetRatio : null;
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
        if (candidates.length >= 2) {
            return {
                isPack: Boolean(matched),
                isMulti: true,
                label: matched ? "Presentación: " + matched.uomName : "Presentación (Pieza)",
                currentRatio: matched ? matched.ratio : 1,
                candidates,
            };
        }
        const only = candidates[0];
        if (!matched) {
            return {
                isPack: false,
                isMulti: false,
                label: "Cambiar a " + only.uomName,
                currentRatio: 1,
                nextRatio: only.ratio,
                candidates,
            };
        }
        return {
            isPack: true,
            isMulti: false,
            label: "Cambiar a Piezas",
            currentRatio: matched.ratio,
            nextRatio: 1,
            candidates,
        };
    },
    async onToggleSelectedLinePack() {
        const order = this.pos?.getOrder?.();
        const line = order?.getSelectedOrderline?.();
        const info = this.selectedLinePackToggle;
        if (!line || !info) {
            return;
        }
        const tmpl = line.product_id?.product_tmpl_id;
        if (tmpl && !tmpl._rddFetchedUoms && !(tmpl.uom_ids?.length > 1) && !(tmpl.raw?.uom_ids?.length > 1)) {
            tmpl._rddFetchedUoms = true;
            try {
                const res = await this.pos.data.call("product.template", "read", [[tmpl.id], ["uom_ids"]]);
                if (res && res[0]?.uom_ids?.length) {
                    tmpl._rddCachedUomIds = res[0].uom_ids;
                }
            } catch {
                // ignore offline
            }
        }
        const refreshed = this.selectedLinePackToggle || info;
        if (!refreshed.isMulti) {
            applyPresentationToLine(order, line, refreshed.currentRatio, refreshed.nextRatio);
            return;
        }
        const popupInfo = refreshed;
        const baseName = line.product_id?.uom_id?.name || "Unidades";
        const list = [
            {
                id: "base",
                label: "Pieza (" + baseName + ")",
                isSelected: !popupInfo.isPack,
                item: 1,
            },
            ...popupInfo.candidates.map((c) => ({
                id: "uom_" + c.uomId,
                label: c.uomName + " (" + Math.round(c.ratio) + " " + baseName + ")",
                isSelected: popupInfo.isPack && Math.abs(popupInfo.currentRatio - c.ratio) < 1e-3,
                item: c.ratio,
            })),
        ];
        const chosenRatio = await makeAwaitable(this.dialog, SelectionPopup, {
            title: "Selecciona presentación",
            list,
        });
        if (chosenRatio !== undefined && chosenRatio !== null) {
            applyPresentationToLine(order, line, popupInfo.currentRatio, chosenRatio);
        }
    },
});


patch(GeneratePrinterData.prototype, {
    generateLineData() {
        const rows = super.generateLineData();
        const lines = this.order?.lines || [];
        return rows.map((row, idx) => {
            const line = lines[idx];
            if (!line) {
                return row;
            }
            const pack = getMatchedPack(line);
            if (!pack) {
                return row;
            }
            const packUnitPrice =
                pack.packQty !== 0 ? Math.abs((line.displayPrice || 0) / pack.packQty) : 0;
            const formattedPackPrice = line.currency
                ? formatCurrency(packUnitPrice, line.currency.id)
                : row.unit_price;
            return {
                ...row,
                qty: pack.packQty,
                product_data: {
                    ...row.product_data,
                    display_name: (row.product_data?.display_name || "") + " (" + pack.uomName + ")",
                },
                product_uom_name: pack.uomName,
                unit_price: formattedPackPrice,
            };
        });
    },
    generateReceiptData() {
        const data = super.generateReceiptData();
        const lines = this.order?.lines || [];
        if (data?.extra_data && lines.length) {
            let totalCount = 0;
            for (const line of lines) {
                const pack = getMatchedPack(line);
                totalCount += pack ? pack.packQty : (line.qty || 0);
            }
            data.extra_data.total_item_count = Math.round(totalCount * 1000) / 1000;
        }
        return data;
    },
});


patch(PosOrderline.prototype, {
    setOptions(options) {
        const res = super.setOptions(options);
        try {
            const code = options?.code;
            if (code && this.models?.["product.uom"]) {
                const byBarcode = this.models["product.uom"].getAllBy("barcode");
                const pu = byBarcode?.[code.code] || byBarcode?.[code.base_code];
                if (pu && pu.uom_id) {
                    const baseFactor =
                        this.product_id?.product_tmpl_id?.uom_id?.factor ||
                        this.product_id?.uom_id?.factor ||
                        1;
                    const ratio = (pu.uom_id.factor || 1) / baseFactor;
                    if (ratio > 1.001) {
                        this._rddPackRatio = ratio;
                        this._rddPackName = pu.uom_id.name;
                        this._rddPackUomId = pu.uom_id.id;
                    }
                }
            }
        } catch {
            // ignore
        }
        return res;
    },
});
