const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
let serial = 0;
class PosStore {
    constructor(policy = 'one') {
        this.config = {id: 53, active_ticket_policy: policy};
        this.orders = [];
        this.device = {identifier:1};
        this.notices = [];
        this.dialog = { add: (_class, props) => this.notices.push(props) };
    }
    getOpenOrders() { return this.orders.filter(order => !order.finalized); }
    getOrder() { return this.selected; }
    setOrder(order) { this.selected = order; }
    createNewOrder(data = {}) {
        const order = {uuid: `order-${++serial}`, config_id: this.config, state: 'draft', lines: [], isSynced:false, pos_reference:`261-${this.config.id}-${serial}`, ...data};
        Object.defineProperty(order, 'finalized', {get: () => order.state !== 'draft'});
        order.updateSavedQuantity = () => {};
        order.isEmptyOrder = () => order.lines.length === 0;
        this.orders.push(order);
        return order;
    }
    createOrderIfNeeded(data = {}) { return this.createNewOrder(data); }
    addNewOrder(data = {}) { const order = this.createOrderIfNeeded(data); this.setOrder(order); return order; }
    closeOtherTabs() { this.nativeTabClose = true; }
    async processServerData() { this.processed = true; }
}
class PosDataPlugin { async _onWillStart() { this.dataRead = true; } }
class TicketScreen {
    constructor(pos) { this.pos = pos; }
    onClickNewOrder() { return this.pos.createNewOrder({preset_id: 5}); }
    async onDoRefund() { this.refundStarted = true; }
}
function patch(target, methods) {
    const parent = Object.create(Object.getPrototypeOf(target));
    for (const key of Reflect.ownKeys(methods)) {
        if (Object.getOwnPropertyDescriptor(target,key)) Object.defineProperty(parent,key,Object.getOwnPropertyDescriptor(target,key));
    }
    Object.setPrototypeOf(methods,parent);
    Object.defineProperties(target,Object.getOwnPropertyDescriptors(methods));
}
const handlers = new Map();
const sourcePath = path.join(__dirname,'../static/src/app/single_active_ticket.js');
if (fs.existsSync(sourcePath)) {
    const source = fs.readFileSync(sourcePath,'utf8').replace(/^import .*;\s*$/gm,'').replace(/^export /gm,'');
    vm.runInNewContext(source, {PosStore, PosDataPlugin, TicketScreen, patch, AlertDialog:class {},
        _t:text=>text, registry:{category:()=>({add:(key,fn)=>handlers.set(key,fn)})},
        acquireSingleTicketTab:async()=>{}, session:{db:'qa'}, odoo:{pos_config_id:53}});
}
let passed = 0;
function test(name, fn) { fn(); passed++; console.log('PASS', name); }
test('one mode prevents direct duplicate creation',()=>{
    const pos = new PosStore(); pos.addNewOrder();
    assert.throws(()=>pos.createNewOrder(), error=>error.name==='SingleActiveTicketError');
    assert.equal(pos.orders.length,1);
});
test('plus reuses current ticket without applying partner or lines',()=>{
    const pos=new PosStore(); const first=pos.addNewOrder();
    assert.equal(pos.addNewOrder(),first);
    assert.equal(pos.orders.length,1);
    assert.ok(pos.notices.length);
    assert.throws(()=>pos.addNewOrder({partner_id:99,is_refund:true}),error=>error.name==='SingleActiveTicketError');
    assert.equal(first.partner_id,undefined); assert.deepEqual(first.lines,[]);
});
test('unlimited preserves native multiple tickets',()=>{
    const pos=new PosStore('unlimited'); pos.addNewOrder(); pos.addNewOrder(); pos.createNewOrder();
    assert.equal(pos.orders.length,3);
});
test('paid and cancelled tickets free the slot',()=>{
    const pos=new PosStore(); pos.addNewOrder().state='paid'; pos.addNewOrder().state='cancel'; pos.addNewOrder();
    assert.equal(pos.getOpenOrders().length,1);
});
test('empty tickets and partial payments occupy the slot',()=>{
    const pos=new PosStore(); const first=pos.addNewOrder(); first.payment_ids=[{amount:1}];
    assert.equal(pos.addNewOrder(),first); assert.equal(pos.orders.length,1);
});
test('other boxes do not occupy this box slot',()=>{
    const pos=new PosStore(); pos.createNewOrder({config_id:{id:45}}); pos.addNewOrder();
    assert.equal(pos.orders.length,2);
});
test('legacy multiple drafts survive and block further creation',()=>{
    const pos=new PosStore('unlimited'); pos.addNewOrder(); pos.addNewOrder(); pos.config.active_ticket_policy='one';
    assert.throws(()=>pos.createNewOrder(),error=>error.name==='SingleActiveTicketError');
    assert.equal(pos.orders.length,2); assert.equal(pos.orders.filter(order=>order.state==='draft').length,2);
});
test('orders screen cannot create a second ticket',()=>{
    const pos=new PosStore(); pos.addNewOrder(); new TicketScreen(pos).onClickNewOrder();
    assert.equal(pos.orders.length,1); assert.ok(pos.notices.length);
});
test('refund cannot mix into a pending ticket',()=>{
    const pos=new PosStore(); const first=pos.addNewOrder();first.lines=[{id:1}];
    const screen=new TicketScreen(pos);screen.onDoRefund();
    assert.equal(screen.refundStarted,undefined);assert.equal(first.lines.length,1);
});
test('single mode does not send native close-other-tabs message',()=>{
    const pos=new PosStore();pos.closeOtherTabs();assert.equal(pos.nativeTabClose,undefined);
    pos.config.active_ticket_policy='unlimited';pos.closeOtherTabs();assert.equal(pos.nativeTabClose,true);
});
test('other browser synced drafts do not consume this browser slot',()=>{
    const pos = new PosStore('unlimited');
    pos.createNewOrder({isSynced:true,pos_reference:'2699-53-000001'});
    pos.config.active_ticket_policy='one';pos.addNewOrder();
    assert.equal(pos.orders.length,2);
});
console.log(`${passed} single-ticket scenarios passed`);
