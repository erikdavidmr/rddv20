import asyncio,json,re
from pathlib import Path
from playwright.async_api import async_playwright
BASE='http://127.0.0.1:18097';ROOT=Path('/home/erik/OdooProyectos/Odoo20e');OUT=ROOT/'rddv20_repo/docs/single_active_ticket'
creds={}
for line in (ROOT/'accesos_rddv20v1').read_text().splitlines():
 if ':' in line:
  k,v=line.split(':',1);creds[k.strip().lower()]=v.strip()
rows=json.loads(Path('/tmp/rdd_cashier_clone_credentials.json').read_text())
ADMIN_CONTEXT=None
ADMIN_COMPANIES=[]
async def auth(ctx,login,password):
 r=await ctx.request.post(BASE+'/web/session/authenticate',data={'jsonrpc':'2.0','method':'call','params':{'db':'rddv20v1_tiers_test','login':login,'password':password}})
 d=await r.json();assert d.get('result',{}).get('uid')
 global ADMIN_COMPANIES
 if login==creds['user']:
  ADMIN_COMPANIES=[int(x) for x in d['result']['user_companies']['allowed_companies']]
 return d['result']['uid']
async def rpc(ctx,model,method,args,cid):
 r=await ctx.request.post(BASE+'/web/dataset/call_kw/'+model+'/'+method,data={'jsonrpc':'2.0','method':'call','params':{'model':model,'method':method,'args':args,'kwargs':{'context':{'allowed_company_ids':ADMIN_COMPANIES if ctx is ADMIN_CONTEXT else [cid]}}}})
 return await r.json()
async def dismiss(p):
 d=p.get_by_role('dialog');await d.get_by_role('button').last.click();await d.wait_for(state='hidden')
async def state(p):
 return await p.evaluate('''()=>{const pos=odoo.__WOWL_DEBUG__.root.env.services.pos;return {policy:pos.config.active_ticket_policy,role:pos.accessRight.cashier?._role,employee:pos.accessRight.cashier?.id,current:pos.getOrder()?.uuid,own:pos._singleTicketOrders().map(o=>({uuid:o.uuid,lines:o.lines.length})),drafts:pos.getOpenOrders().filter(o=>o.config_id?.id===pos.config.id).map(o=>({uuid:o.uuid,state:o.state,lines:o.lines.length}))}}''')
async def enter(p,row):
 await p.locator('.open-register-btn, .more-btn').first.wait_for(timeout=180000)
 unlock=p.get_by_role('button',name='Desbloquear caja registradora',exact=True)
 if await unlock.count() and await unlock.is_visible():
  await unlock.click();await p.wait_for_timeout(2000)
 chooser=p.locator('.select-cashier')
 if await chooser.count() and await chooser.is_visible():
  name=await p.evaluate('(id)=>odoo.__WOWL_DEBUG__.root.env.services.pos.models["hr.employee"].get(id).name',row['employee'])
  await chooser.click();choice=p.get_by_role('dialog').get_by_text(name,exact=True)
  await choice.click()
 try:await p.locator('.more-btn').wait_for(timeout=30000)
 except Exception:
  print('ENTER FAILURE',row['uid'],(await p.locator('body').inner_text())[:1400],flush=True)
  raise
 s=await state(p);assert s['role']=='cashier' and s['employee']==row['employee'],s
async def main():
 global ADMIN_CONTEXT
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True,executable_path=str(Path.home()/'.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'),args=['--no-sandbox'])
  admin=await browser.new_context();await auth(admin,creds['user'],creds['pass']);ADMIN_CONTEXT=admin
  results=json.loads((OUT/'cashiers.json').read_text()) if (OUT/'cashiers.json').exists() else []
  for row in rows:
   if any(r['uid']==row['uid'] for r in results): continue
   await rpc(admin,'pos.config','write',[[row['config']],{'active_ticket_policy':'one'}],row['company'])
   print('START',row['name'],flush=True)
   ctx=await browser.new_context(viewport={'width':1440,'height':1000},locale='es-MX')
   assert await auth(ctx,row['login'],row['password'])==row['uid']
   await ctx.add_cookies([{'name':'cids','value':str(row['company']),'domain':'127.0.0.1','path':'/'}])
   p=await ctx.new_page();errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
   await p.goto(BASE+'/pos/ui/'+str(row['config']),wait_until='domcontentloaded')
   await enter(p,row);print('ENTERED',row['uid'],flush=True)
   s=await state(p);assert s['policy']=='one'
   if row['uid']==12:
    await p.get_by_role('button',name='Calculadora (F4)',exact=True).click();d=p.get_by_role('dialog')
    await d.get_by_placeholder('Escanea código de barras o escribe nombre / código...').fill('PILOT-GOMLN-PAQ')
    await d.get_by_role('button',name=re.compile('Agregar al Ticket:')).click(timeout=30000)
    await d.wait_for(state='hidden')
   else:
    # Islas uses an existing product of its own catalogue; San Juan pilots are company-specific.
    product=await p.evaluate("""()=>{const pos=odoo.__WOWL_DEBUG__.root.env.services.pos;const p=pos.models['product.template'].find(p=>!p.tracking && !p.to_weight && p.product_variant_ids?.length===1 && !p.combo_ids?.length && p.list_price>0);return p?{id:p.id,name:p.name}:null}""")
    assert product, 'No untracked sale product available in Islas catalogue'
    print('ISLAS PRODUCT',product,flush=True)
    await p.get_by_placeholder('Buscar productos...',exact=True).fill(product['name'])
    await p.locator(f'.product[data-product-id="{product["id"]}"]').click(timeout=30000)
   try:await p.locator('.orderline').first.wait_for(timeout=12000)
   except Exception:
    print('PRODUCT FAILURE',(await p.locator('body').inner_text())[:3500],'JS',errors[:3],flush=True)
    await p.screenshot(path='/tmp/rdd_islas_product_failure.png')
    raise
   original=await state(p)
   await p.locator('.list-plus-btn').first.click()
   await p.get_by_role('dialog').get_by_text('Un ticket activo',exact=True).wait_for()
   assert (await state(p))['current']==original['current']
   assert len((await state(p))['drafts'])==1
   await p.screenshot(path=str(OUT/f'cajero_{row["uid"]}_ticket_unico.png'))
   await dismiss(p)
   await p.get_by_role('button',name='Órdenes',exact=True).click()
   # Native orders screen uses a button with a plus icon; service direct guard also checked.
   direct=await p.evaluate('''()=>{try{odoo.__WOWL_DEBUG__.root.env.services.pos.createNewOrder({partner_id:999});return 'not-blocked'}catch(e){return e.name}}''')
   assert direct=='SingleActiveTicketError'
   register=p.get_by_role('button',name='Registrar',exact=True)
   await register.click()
   before_reload=await state(p);await p.reload(wait_until='domcontentloaded');await enter(p,row)
   assert (await state(p))['current']==before_reload['current']
   print('PLUS/DIRECT/RELOAD PASS',row['uid'],flush=True)
   second=await ctx.new_page();await second.goto(BASE+'/pos/ui/'+str(row['config']),wait_until='domcontentloaded')
   await second.locator('#single-ticket-tab-blocked').wait_for(timeout=45000)
   assert (await state(p))['current']==original['current']
   await second.screenshot(path=str(OUT/f'cajero_{row["uid"]}_segunda_pestana.png'))
   await p.close()
   async with second.expect_navigation(wait_until='domcontentloaded'):
    await second.get_by_role('button',name='Reintentar',exact=True).click()
   p=second;await enter(p,row)
   assert (await state(p))['current']==original['current']
   print('SECOND TAB/RETRY PASS',row['uid'],flush=True)
   # Complete a real cash checkout in the isolated database; it must free the slot.
   await p.get_by_role('button',name='Pago',exact=True).click()
   cash=p.locator('.paymentmethod').filter(has_text=re.compile('EFECTIVO|Efectivo|Cash',re.I)).first
   await cash.click();await p.locator('.validation-button.next').click()
   await p.wait_for_function('''()=>{const pos=odoo.__WOWL_DEBUG__.root.env.services.pos;return pos.router.currentScreen()!=="PaymentScreen"}''',timeout=60000)
   print('PAYMENT SCREEN',row['uid'],p.url,flush=True)
   # Complete the native feedback screen before returning to the register.
   feedback=p.locator('.feedback-screen .validation').first
   if await feedback.count(): await feedback.click()
   await p.locator('.feedback-screen').wait_for(state='hidden',timeout=30000)
   await p.get_by_role('button',name='Registrar',exact=True).click()
   after_paid=await state(p)
   assert after_paid['current']!=original['current'] and len(after_paid['own'])==1,after_paid
   noedit=await rpc(ctx,'pos.config','write',[[row['config']],{'active_ticket_policy':'unlimited'}],row['company'])
   assert noedit.get('error',{}).get('data',{}).get('name')=='odoo.exceptions.AccessError'
   changed=await rpc(admin,'pos.config','write',[[row['config']],{'active_ticket_policy':'unlimited'}],row['company']);assert changed.get('result'), changed.get('error',{}).get('data',{}).get('message')
   await p.reload(wait_until='domcontentloaded');await enter(p,row)
   await p.locator('.list-plus-btn').first.click();await p.wait_for_timeout(800)
   unlimited=await state(p);assert len(unlimited['drafts'])>=2,unlimited
   await p.screenshot(path=str(OUT/f'cajero_{row["uid"]}_ilimitado.png'))
   results.append({'uid':row['uid'],'name':row['name'],'role':'cashier','box':row['config'],
    'plus_blocked':True,'direct_creation_blocked':True,'reload_preserves_ticket':True,
    'second_tab_blocked':True,'retry_recovers_ticket':True,'real_cash_checkout_frees_slot':True,
    'cashier_cannot_change_policy':True,'unlimited_allows_multiple':True,'page_errors':errors})
   (OUT/'cashiers.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
   await ctx.close()
   await rpc(admin,'pos.config','write',[[row['config']],{'active_ticket_policy':'one'}],row['company'])
   print('PASS',row['name'],flush=True)
  await browser.close()
asyncio.run(main())
