const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/src/app/price_calculator_popup/price_calculator_popup.js'), 'utf8')
    .replace(/^import .*;$/gm, '').replace('export class ', 'class ') + '\nglobalThis.Popup = PriceCalculatorPopup;';
const context = { Component: class {}, Dialog: {}, setTimeout: () => 0, clearTimeout: () => {}, console, _t: (text) => text };
vm.runInNewContext(source, context);
function deferred() { let resolve, reject; const promise = new Promise((a,b) => { resolve=a; reject=b; }); return {promise,resolve,reject}; }
function popup() {
    const p = Object.create(context.Popup.prototype);
    p.state = { selectedProduct: {id: 5862, is_weight:true, price_incl:103.61}, calculatedQty:1, calculatedMoney:103.61, inputQty:'1', inputMoney:'103.61' };
    const order = {pricelist_id:{id:69}};
    p.calls=[]; p.notifications=[]; p.additions=[];
    p.notification={add:(...a)=>p.notifications.push(a)};
    p.pos={ getOrder:()=>order, data:{call:(...args)=>{const d=deferred(); p.calls.push({args,...d}); return d.promise;}}, models:{'product.product':{get:()=>({id:5862,product_tmpl_id:{id:5862}})}}, addLineToCurrentOrder:async (...args)=>{p.additions.push(args);return {};}};
    p.props={close:()=>{p.closed=true}}; p.moneyInputRef=()=>null; p.searchInputRef=()=>null;
    return p;
}
const quote = (qty,total) => ({quantity:qty,total_included:total,price_unit:140.7,price_incl:151.96,leftover:0});
test('weight input uses server quote and blocks insertion while pending', async ()=>{
    const p=popup(); const pending=p.onQtyInput({target:{value:'0.100'}});
    assert.equal(p.state.isCalculating,true);
    assert.equal(p.calls[0].args[1],'calculate_price_calculator');
    assert.equal(p.calls[0].args[2][2],.1);
    p.calls[0].resolve(quote(.1,15.2)); await pending;
    assert.equal(p.state.calculatedMoney,15.2); assert.equal(p.state.calculatedQty,.1);
});
test('older responses cannot overwrite a newer input', async ()=>{
    const p=popup(); const a=p.onQtyInput({target:{value:'.1'}}); const b=p.onQtyInput({target:{value:'.25'}});
    p.calls[1].resolve(quote(.25,28.49)); await b;
    p.calls[0].resolve(quote(.1,15.2)); await a;
    assert.equal(p.state.calculatedMoney,28.49); assert.equal(p.state.calculatedQty,.25);
});
test('budget keeps requested amount and shows returned affordable weight', async ()=>{
    const p=popup(); const pending=p.onMoneyInput({target:{value:'29'}});
    assert.equal(p.calls[0].args[2][3],29);
    p.calls[0].resolve({...quote(.254,28.95),leftover:.05}); await pending;
    assert.equal(p.state.inputMoney,'29'); assert.equal(p.state.calculatedQty,.254); assert.equal(p.state.leftoverMoney,.05);
});
test('quick weight also requests quantity price', async ()=>{
    const p=popup(); const pending=p.setQuickWeight(250);
    assert.equal(p.calls[0].args[2][2],.25);
    p.calls[0].resolve(quote(.25,28.49)); await pending;
    assert.equal(p.state.calculatedMoney,28.49);
});
test('clearing a product invalidates an outstanding quote', async ()=>{
    const p=popup(); const pending=p.onQtyInput({target:{value:'.1'}}); p.clearSelectedProduct();
    p.calls[0].resolve(quote(.1,15.2)); await pending;
    assert.equal(p.state.selectedProduct,null); assert.equal(p.state.calculatedQty,0);
});
test('failed quotes cannot leave a previous quantity ready to add', async ()=>{
    const p=popup(); const pending=p.onQtyInput({target:{value:'.1'}});
    p.calls[0].reject(new Error('offline')); await pending;
    assert.equal(p.state.calculatedQty,0); assert.ok(p.state.calculationError); assert.equal(p.state.isCalculating,false);
    await p.addToOrder(); assert.equal(p.additions.length,0);
});
test('pricelist change during quote cannot apply old prices', async ()=>{
    const p=popup(); const pending=p.onQtyInput({target:{value:'.1'}}); p.pos.getOrder().pricelist_id={id:73};
    p.calls[0].resolve(quote(.1,15.2)); await pending;
    assert.equal(p.state.calculatedQty,0); assert.ok(p.state.calculationError);
});
test('adding revalidates and inserts the server price as an automatic line', async ()=>{
    const p=popup(); const calculation=p.onQtyInput({target:{value:'.25'}});
    p.calls[0].resolve(quote(.25,28.49)); await calculation;
    const adding=p.addToOrder();
    assert.equal(p.calls.length,2); assert.equal(p.additions.length,0);
    await p.addToOrder();
    p.calls[1].resolve(quote(.25,28.49)); await adding;
    assert.equal(p.additions.length,1);
    assert.equal(p.additions[0][0].price_unit,140.7);
    assert.equal(p.additions[0][0].price_type,'original');
    assert.equal(p.additions[0][0].qty,.25);
});
test('a changed fiscal position invalidates a pending quote', async ()=>{
    const p=popup(); p.pos.getOrder().fiscal_position_id={id:1};
    const pending=p.onQtyInput({target:{value:'.1'}});
    assert.equal(p.calls[0].args[2][4],1);
    p.pos.getOrder().fiscal_position_id={id:2};
    p.calls[0].resolve(quote(.1,15.2)); await pending;
    assert.equal(p.state.calculatedQty,0); assert.ok(p.state.calculationError);
});
test('closing while loading the product cannot insert a line later', async ()=>{
    const p=popup(); const calculation=p.onQtyInput({target:{value:'.25'}});
    p.calls[0].resolve(quote(.25,28.49)); await calculation;
    const loaded=deferred(); p.pos.models['product.product'].get=()=>null; p.pos.loadNewProducts=()=>loaded.promise;
    const adding=p.addToOrder(); p.calls[1].resolve(quote(.25,28.49));
    await Promise.resolve(); await Promise.resolve();
    p.cancel(); p.pos.models['product.product'].get=()=>({id:5862,product_tmpl_id:{id:5862}}); loaded.resolve(); await adding;
    assert.equal(p.additions.length,0);
});
test('a failed sibling request clears the pending calculation state', async ()=>{
    const p=popup(); const calculating=p.onQtyInput({target:{value:'.1'}});
    const sibling=p.onSelectSibling({id:5863});
    p.calls[1].reject(new Error('offline')); await sibling;
    p.calls[0].resolve(quote(.1,15.2)); await calculating;
    assert.equal(p.state.isCalculating,false); assert.ok(p.state.calculationError); assert.equal(p.state.calculatedQty,0);
});
