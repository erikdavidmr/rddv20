import { Component, proxy, onMounted, onWillUnmount, useProps, signal, t } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useService } from "@web/core/utils/hooks";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { _t } from "@web/core/l10n/translation";

export class PriceCalculatorPopup extends Component {
    static template = "pos_price_checker_calculator.PriceCalculatorPopup";
    static components = { Dialog };
    props = useProps({
        close: t.function(),
    });

    searchInputRef = signal.ref();
    moneyInputRef = signal.ref();
    qtyInputRef = signal.ref();

    setup() {
        this.pos = usePos();
        this.notification = useService("notification");

        this.state = proxy({
            searchQuery: "",
            isSearching: false,
            searchResults: [],
            selectedProduct: null,
            inputMoney: "",
            inputQty: "",
            weightUnit: "kg",
            selectedPack: null,
            calculatedMoney: 0,
            calculatedQty: 0,
            piecesFit: 0,
            leftoverMoney: 0,
            isCalculating: false,
            isAdding: false,
            calculationError: "",
        });

        this.searchTimeout = null;
        this.quoteVersion = 0;
        this.disposed = false;
        onWillUnmount(() => {
            this.disposed = true;
            this.quoteVersion++;
            clearTimeout(this.searchTimeout);
        });

        useHotkey("escape", () => this.cancel());
        useHotkey("enter", () => this.onEnterPress());

        onMounted(() => {
            setTimeout(() => {
                const el = this.searchInputRef();
                if (el) {
                    el.focus();
                }
            }, 100);
        });
    }

    cancel() {
        this.disposed = true;
        this.quoteVersion = (this.quoteVersion || 0) + 1;
        this.props.close();
    }

    onSearchInput(ev) {
        this.state.searchQuery = ev.target.value;
        clearTimeout(this.searchTimeout);

        if (!this.state.searchQuery.trim()) {
            this.state.searchResults = [];
            return;
        }

        this.searchTimeout = setTimeout(() => {
            this.performSearch();
        }, 250);
    }

    async onSearchKeyDown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            if (this.state.searchResults.length > 0) {
                this.selectProduct(this.state.searchResults[0]);
            } else if (this.state.searchQuery.trim()) {
                await this.performSearch(true);
            }
        }
    }

    async performSearch(autoSelectFirst = false) {
        const query = this.state.searchQuery.trim();
        if (!query) return;

        this.state.isSearching = true;
        try {
            const order = this.pos.getOrder();
            const pricelistId = order?.pricelist_id?.id || false;

            const results = await this.pos.data.call(
                "product.product",
                "search_price_calculator_products",
                [query, pricelistId, false, 12]
            );

            if (this.disposed || this.state.isAdding || query !== this.state.searchQuery.trim()) return;
            this.state.searchResults = results || [];

            if (autoSelectFirst && this.state.searchResults.length > 0) {
                this.selectProduct(this.state.searchResults[0]);
            } else if (this.state.searchResults.length === 1 && query.length >= 4) {
                this.selectProduct(this.state.searchResults[0]);
            }
        } catch (error) {
            console.error("Error searching products for calculator:", error);
        } finally {
            this.state.isSearching = false;
        }
    }

    selectProduct(product) {
        if (this.state.isAdding) return;
        this.state.selectedProduct = product;
        this.state.searchResults = [];

        this.state.inputQty = product.is_weight ? "1.000" : "1";
        this._calculate("quantity", 1);

        // Auto enfocar el campo de dinero para cálculo rápido
        setTimeout(() => {
            const el = this.moneyInputRef();
            if (el) {
                el.focus();
                el.select();
            }
        }, 100);
    }

    async onSelectSibling(sibling) {
        if (this.state.isAdding) return;
        const version = this.quoteVersion = (this.quoteVersion || 0) + 1;
        this.state.isCalculating = true;
        this.state.calculatedQty = 0;
        this.state.calculatedMoney = 0;
        this.state.calculationError = "";
        try {
            const order = this.pos.getOrder();
            const pricelistId = order?.pricelist_id?.id || false;
            const fullSibling = await this.pos.data.call(
                "product.product",
                "get_price_calculator_product_by_id",
                [sibling.id, pricelistId]
            );
            if (fullSibling && !this.disposed && version === this.quoteVersion) {
                this.selectProduct(fullSibling);
            }
        } catch (err) {
            if (!this.disposed && version === this.quoteVersion) {
                this.state.calculationError = _t("No se pudo cargar la presentación. Vuelve a intentar.");
                this.notification.add(this.state.calculationError, { type: "danger" });
            }
        } finally {
            if (!this.disposed && version === this.quoteVersion) {
                this.state.isCalculating = false;
            }
        }
    }

    clearSelectedProduct() {
        if (this.state.isAdding) return;
        this.quoteVersion = (this.quoteVersion || 0) + 1;
        this.lastCalculation = null;
        this.state.isCalculating = false;
        this.state.calculationError = "";
        this.state.selectedProduct = null;
        this.state.searchQuery = "";
        this.state.searchResults = [];
        this.state.inputMoney = "";
        this.state.inputQty = "";
        this.state.calculatedMoney = 0;
        this.state.calculatedQty = 0;
        this.state.piecesFit = 0;
        this.state.leftoverMoney = 0;

        setTimeout(() => {
            const el = this.searchInputRef();
            if (el) {
                el.focus();
            }
        }, 100);
    }

    async _calculate(mode, value) {
        const product = this.state.selectedProduct;
        if (!product || this.disposed) return false;
        const version = this.quoteVersion = (this.quoteVersion || 0) + 1;
        const order = this.pos.getOrder();
        const pricelistId = order?.pricelist_id?.id || false;
        const fiscalPositionId = order?.fiscal_position_id?.id || false;
        this.lastCalculation = { mode, value };
        this.state.isCalculating = true;
        this.state.calculationError = "";
        this.state.calculatedQty = 0;
        this.state.calculatedMoney = 0;
        try {
            if (!Number.isFinite(value) || value < 0) {
                throw new Error(_t("Escribe una cantidad o presupuesto válido."));
            }
            const result = await this.pos.data.call(
                "product.product", "calculate_price_calculator",
                [product.id, pricelistId, mode === "quantity" ? value : null, mode === "budget" ? value : null, fiscalPositionId]
            );
            if (this.disposed || version !== this.quoteVersion || this.state.selectedProduct?.id !== product.id) {
                return false;
            }
            if (order !== this.pos.getOrder() || pricelistId !== (order?.pricelist_id?.id || false) ||
                fiscalPositionId !== (order?.fiscal_position_id?.id || false)) {
                throw new Error(_t("Cambió la tarifa. Vuelve a calcular antes de agregar."));
            }
            this.state.calculatedQty = result.quantity;
            this.state.calculatedMoney = result.total_included;
            if (mode !== "quantity") {
                if (product.is_weight) {
                    this.state.inputQty =
                        this.state.weightUnit === "g"
                            ? String(Math.round(result.quantity * 1000))
                            : result.quantity.toFixed(3);
                } else if (this.state.selectedPack && this.state.selectedPack.qty > 1) {
                    this.state.inputQty = String(
                        Math.max(1, Math.floor(result.quantity / this.state.selectedPack.qty))
                    );
                } else {
                    this.state.inputQty = String(result.quantity);
                }
            }
            if (mode === "quantity") {
                this.state.inputMoney = result.total_included.toFixed(2);
            }
            this.state.piecesFit = product.is_weight ? 0 : result.quantity;
            this.state.leftoverMoney = result.leftover;
            this.state.selectedProduct.price_incl = result.price_incl;
            this.state.selectedProduct.price_unit = result.price_unit;
            return true;
        } catch (error) {
            if (!this.disposed && version === this.quoteVersion) {
                this.state.calculationError = _t("No se pudo calcular. Revisa la conexión y vuelve a intentar.");
                this.notification.add(this.state.calculationError, { type: "danger" });
            }
            return false;
        } finally {
            if (!this.disposed && version === this.quoteVersion) {
                this.state.isCalculating = false;
            }
        }
    }

    onMoneyInput(ev) {
        this.state.inputMoney = ev.target.value;
        return this._calculate("budget", Number(ev.target.value));
    }

    onQtyInput(ev) {
        const valStr = ev.target.value;
        this.state.inputQty = valStr;
        const num = Number(valStr);
        if (!valStr || isNaN(num) || num <= 0) {
            this.quoteVersion++;
            this.state.calculatedQty = 0;
            this.state.calculatedMoney = 0;
            this.state.inputMoney = "";
            this.state.calculationError = "";
            return;
        }
        let effectiveQty = num;
        if (this.state.selectedProduct?.is_weight && this.state.weightUnit === "g") {
            effectiveQty = num / 1000;
        } else if (!this.state.selectedProduct?.is_weight && this.state.selectedPack?.qty > 1) {
            effectiveQty = num * this.state.selectedPack.qty;
        }
        return this._calculate("quantity", effectiveQty);
    }

    selectPack(pack) {
        this.state.selectedPack = pack || null;
        const currentPacks = Math.max(1, Math.round(Number(this.state.inputQty) || 1));
        this.state.inputQty = String(currentPacks);
        const effectiveQty = pack && pack.qty > 1 ? currentPacks * pack.qty : currentPacks;
        return this._calculate("quantity", effectiveQty);
    }

    setWeightUnit(unit) {
        if (this.state.weightUnit === unit) return;
        this.state.weightUnit = unit;
        if (this.state.calculatedQty > 0) {
            this.state.inputQty =
                unit === "g"
                    ? String(Math.round(this.state.calculatedQty * 1000))
                    : this.state.calculatedQty.toFixed(3);
        }
    }

    setQuickWeight(grams) {
        this.state.inputQty =
            this.state.weightUnit === "g" ? String(grams) : (grams / 1000).toFixed(3);
        return this._calculate("quantity", grams / 1000);
    }

    onEnterPress() {
        if (this.state.selectedProduct && this.state.calculatedQty > 0) {
            this.addToOrder();
        }
    }

    async addToOrder() {
        if (!this.state.selectedProduct || this.state.calculatedQty <= 0 ||
            this.state.isCalculating || this.state.isAdding || this.state.calculationError || !this.lastCalculation) {
            return;
        }
        this.state.isAdding = true;
        try {
            // Requote the original input in the current order/pricelist. This
            // also prevents submitting a stale price after a tariff switch.
            const { mode, value } = this.lastCalculation;
            if (!await this._calculate(mode, value) || this.state.calculatedQty <= 0) return;
            const version = this.quoteVersion;
            const prod = this.state.selectedProduct;
            const priceUnit = prod.price_unit;
            const qty = this.state.calculatedQty;
            const order = this.pos.getOrder();
            const pricelistId = order?.pricelist_id?.id || false;
            const fiscalPositionId = order?.fiscal_position_id?.id || false;
            let posProduct = this.pos.models["product.product"].get(prod.id);
            if (!posProduct) {
                await this.pos.loadNewProducts([["id", "=", prod.id]], 0, 1);
                posProduct = this.pos.models["product.product"].get(prod.id);
            }
            if (this.disposed || version !== this.quoteVersion) return;
            if (!posProduct || order !== this.pos.getOrder() || pricelistId !== (order?.pricelist_id?.id || false) ||
                fiscalPositionId !== (order?.fiscal_position_id?.id || false)) {
                this.state.calculatedQty = 0;
                this.state.calculationError = _t("El producto o la tarifa cambió. Vuelve a calcular.");
                this.notification.add(this.state.calculationError, { type: "warning" });
                return;
            }
            const line = await this.pos.addLineToCurrentOrder(
                {
                    product_id: posProduct, product_tmpl_id: posProduct.product_tmpl_id,
                    qty, price_unit: priceUnit, price_type: "original",
                },
                {}, false
            );
            if (line) {
                if (!prod.is_weight && this.state.selectedPack && this.state.selectedPack.qty > 1) {
                    line._rddPackRatio = this.state.selectedPack.qty;
                    line._rddPackName = this.state.selectedPack.name;
                    line._rddPackUomId = this.state.selectedPack.id;
                }
                this.notification.add(_t("Producto agregado al ticket."), { type: "success" });
                this.props.close();
            }
        } catch (error) {
            this.notification.add(_t("No se pudo agregar el producto al ticket."), { type: "danger" });
        } finally {
            this.state.isAdding = false;
        }
    }

    formatCurrency(amount) {
        return this.pos.formatCurrency(amount || 0);
    }
}
