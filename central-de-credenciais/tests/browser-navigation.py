from playwright.sync_api import sync_playwright
import os
from pathlib import Path
base={'id':'12345678-1234-4123-8123-123456789abc','name':'Credencial de demonstração','type':'other','credentialFormat':'Senha','provider':'Laboratório','service':'Serviço de teste','purpose':'Teste de interface','account':'','scope':'teste:usar','projectIds':[],'consumers':[],'environment':'teste','configLocation':'','vaultItemName':'','vaultItemId':'','vaultState':'not_stored','vaultVersion':0,'expiresAt':'','status':'active','responsible':'Proprietário','rotationMethod':'','revokeUrl':'','notes':'','createdAt':'2026-12-05T12:00:00Z','updatedAt':'2026-12-05T12:00:00Z'}
items=[base,{**base,'id':'22345678-1234-4123-8123-123456789abc','name':'Credencial armazenada','vaultState':'stored','vaultItemId':'b'*32,'vaultVersion':1}]
def catalog():return {'items':items,'total':len(items),'audit':[],'integrity':'valid','centralMetadataWritesEnabled':True,'centralSecretWritesEnabled':True,'openBaoVerification':{'state':'verified'},'ownerInventoryStatus':{'state':'ready','write_enabled':True},'accessRequests':[]}
approvals=[]
def route(r):
 url=r.request.url
 if url.endswith('/delete'):
  items[:] = [x for x in items if x['id']!=base['id']]
  r.fulfill(json={'id':base['id'],'state':'deleted'})
 elif url.endswith('/shared-credentials'):r.fulfill(json={'writable':True,'credentials':[{'name':'fixture','source_id':'b'*32,'label':'Credencial armazenada','provider':'fixture','scope':['teste:usar'],'version':1,'apps':[{'app':'forja-fixture','active':True}]}]})
 elif url.endswith('/access-requests'):
  approvals.append(r.request.post_data_json)
  r.fulfill(json={'changed':True})
 elif url.endswith('/credential-delivery'):r.fulfill(json={'writable':True,'ready':True,'destinations':['forja-fixture'],'options':[{'consumer':'forja-fixture','credential':'fixture','purpose':'teste:usar'}],'permissions':[],'history':[]})
 else:r.fulfill(json=catalog())
with sync_playwright() as p:
 browser_path=os.environ.get('CHROMIUM_PATH')
 b=p.chromium.launch(**({'executable_path':browser_path} if browser_path else {}),headless=True,args=['--no-sandbox'])
 page=b.new_page(ignore_https_errors=True,viewport={'width':1280,'height':800})
 page.route('**/api/v1/**',route)
 errs=[];page.on('pageerror',lambda e:errs.append(str(e)))
 page.goto(os.environ.get('CENTRAL_QA_URL','https://127.0.0.1:18487/'))
 page.locator('[data-credential-consult]').wait_for()
 for w in [320,360,390,768,899,1024,1280,1440]:
  page.set_viewport_size({'width':w,'height':800})
  assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth'),f'overflow {w}'
  assert page.locator('[data-central-view]:visible').count()==1
  if w<900:
   page.locator('.central-menu-toggle').click()
   page.locator('[data-central-nav=solicitacoes]').click()
   assert page.locator('[data-central-view=solicitacoes]').is_visible()
   page.locator('.central-menu-toggle').click()
   page.locator('[data-central-nav=catalogo]').click()
  else:
   page.locator('[data-central-nav=solicitacoes]').click()
   assert page.locator('[data-central-view=solicitacoes]').is_visible()
   page.locator('[data-central-nav=catalogo]').click()
  assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth'),f'overflow after nav {w}'
  if os.environ.get('CENTRAL_QA_SCREENSHOTS'):
   output=Path(os.environ['CENTRAL_QA_SCREENSHOTS']);output.mkdir(parents=True,exist_ok=True);page.screenshot(path=str(output/f'catalog-{w}.png'))
 page.set_viewport_size({'width':1280,'height':800})
 # Real DOM identity and no displacement while pointer rests on a button.
 btn=page.locator('[data-credential-consult]')
 btn.hover()
 initial=btn.bounding_box()
 page.evaluate("window.savedButton=document.querySelector('[data-credential-consult]')")
 items.append({**base,'id':'32345678-1234-4123-8123-123456789abc','name':'Novo pedido em segundo plano'})
 page.evaluate("window.dispatchEvent(new Event('focus'))")
 page.wait_for_timeout(500)
 assert page.evaluate("document.querySelector('[data-credential-consult]')===window.savedButton")
 assert btn.bounding_box()==initial
 assert page.locator('.central-request-count').inner_text()=='2'
 # Move away and blur/focus then request a background read.
 page.mouse.move(0,0)
 page.evaluate('document.activeElement.blur()')
 page.wait_for_timeout(1700)
 page.evaluate("window.dispatchEvent(new Event('focus'))")
 page.wait_for_timeout(500)
 assert page.locator('.credential-record').count()==3
 assert page.evaluate("document.querySelector('[data-credential-consult]')===window.savedButton")
 # Direct scoped access UI.
 page.locator('[data-credential-access]').click()
 page.get_by_text('Autorizar agente e aplicativo',exact=True).wait_for()
 assert page.get_by_text('Credencial armazenada',exact=True).count()>=1
 for w in [320,390,768,1280]:
  page.set_viewport_size({'width':w,'height':800})
  assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
  assert page.locator('.central-agent-options button').count()==4
  assert page.locator('.central-agent-picker input').count()==0
 page.get_by_text('Autorizar agente e aplicativo',exact=True).click()
 assert not approvals
 page.get_by_role('button',name='Dot',exact=True).click()
 assert page.get_by_role('button',name='Dot',exact=True).get_attribute('aria-pressed')=='true'
 page.get_by_role('button',name='Claude',exact=True).click()
 assert page.get_by_role('button',name='Dot',exact=True).get_attribute('aria-pressed')=='false'
 page.get_by_role('button',name='Dot',exact=True).click()
 page.get_by_text('Autorizar agente e aplicativo',exact=True).click()
 page.get_by_text('Acesso concedido.',exact=True).wait_for()
 assert len(approvals)==1 and approvals[0]['access']['agents']==['Dot']
 assert approvals[0]['access']['credential']=='fixture'
 assert approvals[0]['access']['purposes']==['teste:usar']
 page.locator('[data-central-nav=solicitacoes]').click()
 page.locator('[data-credential-cancel-request]').first.click()
 assert page.get_by_role('dialog',name='Cancelar solicitação').is_visible()
 page.get_by_role('dialog',name='Cancelar solicitação').get_by_role('button',name='Cancelar solicitação').click()
 page.wait_for_timeout(500)
 assert page.locator('[data-credential-cancel-request]').count()==1
 assert not errs, errs
 print('PASS 8 viewports, navigation, no overflow, pointer/focus stability, incremental identity, scoped access, cancel')
 b.close()
