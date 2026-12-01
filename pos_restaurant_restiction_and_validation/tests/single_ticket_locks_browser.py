import asyncio,json
from pathlib import Path
from playwright.async_api import async_playwright
base='http://127.0.0.1:18097'
source=Path('/home/erik/OdooProyectos/Odoo20e/rddv20_repo/pos_restaurant_restiction_and_validation/static/src/app/single_ticket_tab_lock.js').read_text()
source='\n'.join(line for line in source.splitlines() if not line.startswith('import ')).replace('export function ','function ')
source='const _t=x=>x;\n'+source+'\nwindow.reserveTest=acquireSingleTicketTab; void 0;'
async def main():
 async with async_playwright() as pw:
  b=await pw.chromium.launch(headless=True,executable_path=str(Path.home()/'.cache/ms-playwright/chromium-1255/chrome-linux64/chrome'),args=['--no-sandbox'])
  c=await b.new_context()
  a=await c.new_page();d=await c.new_page()
  for p in [a,d]:
   await p.goto(base+'/web/login',wait_until='domcontentloaded');await p.evaluate(source)
  print('lock first tab',flush=True)
  await a.evaluate("async()=>{await reserveTest('qa-single-ticket-test');window.hasLock=true}")
  print('lock second tab',flush=True)
  await d.evaluate("()=>{reserveTest('qa-single-ticket-test').then(()=>window.hasLock=true)}")
  await d.locator('#single-ticket-tab-blocked').wait_for()
  assert not await d.evaluate('Boolean(window.hasLock)')
  # A pending offline payload is changed while the second page waits.
  await a.evaluate("localStorage.setItem('qa-ticket-lock-payload','latest-unsynced-lines')")
  print('close owner',flush=True)
  await a.close()
  print('retry reload',flush=True)
  async with d.expect_navigation(wait_until='domcontentloaded'):
   await d.get_by_role('button',name='Reintentar',exact=True).click()
  await d.evaluate(source)
  await d.evaluate("async()=>{await reserveTest('qa-single-ticket-test');window.hasLock=true}")
  assert await d.evaluate("localStorage.getItem('qa-ticket-lock-payload')==='latest-unsynced-lines'")
  await d.reload(wait_until='domcontentloaded');await d.evaluate(source)
  await d.evaluate("async()=>{await reserveTest('qa-single-ticket-test')}")
  result={'exclusive_second_tab':True,'retry_reloads_before_continuing':True,'pending_local_data_preserved':True,'reload_reacquires_lock':True}
  Path('/home/erik/OdooProyectos/Odoo20e/rddv20_repo/docs/single_active_ticket/locks.json').write_text(json.dumps(result,indent=2))
  print('PASS native Web Locks:',result)
  await b.close()
asyncio.run(asyncio.wait_for(main(),timeout=120))
