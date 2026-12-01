const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
let extension;
const source = fs.readFileSync(require('node:path').join(__dirname, '../static/src/app/decrease_quantity_by_manager.js'), 'utf8').replace(/^import .*;\s*$/gm, '');
const line = { id: 100, uuid: 'line-qa', qty: 3, getQuantity() { return this.qty; }, getProduct() { return { id: 1 }; } };
const order = { id: 50, uuid: 'ticket-qa', getSelectedOrderline: () => line, getOrderlines: () => [line], removeOrderline() { line.qty = 0; } };
let requests = 0, syncs = 0;
vm.runInNewContext(source, {
    console: { log() {} }, OrderSummary: class {},
    patch(_target, methods) {
        Object.setPrototypeOf(methods, { async updateSelectedOrderline({ buffer }) { line.qty = Number(buffer); } });
        extension = methods;
    },
});
const ctx = {
    pos: { numpadMode: 'quantity', getOrder: () => order, async syncAllOrders() { syncs++; } },
    _checkIfNeedsManagerApproval: () => true,
    async _requestManagerApproval() { requests++; return false; },
};
(async () => {
    await extension.updateSelectedOrderline.call(ctx, { buffer: '2', key: '2' });
    assert.equal(requests, 1, 'a typed quantity reduction must request authorization');
    assert.equal(line.qty, 3, 'denied reduction must preserve quantity');
    await extension.updateSelectedOrderline.call(ctx, { buffer: null, key: 'Backspace' });
    assert.equal(line.qty, 3, 'denied delete must preserve line');
    ctx._requestManagerApproval = async () => true;
    await extension.updateSelectedOrderline.call(ctx, { buffer: '2', key: '2' });
    assert.equal(line.qty, 2);
    assert.equal(syncs, 1, 'approved edits of saved lines must sync before grant expiration');
    await extension.updateSelectedOrderline.call(ctx, { buffer: '4', key: '4' });
    assert.equal(line.qty, 4, 'quantity increases remain possible');
    console.log('4 quantity authorization scenarios passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
