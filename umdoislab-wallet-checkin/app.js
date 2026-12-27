'use strict';
const byId = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="checkin-token"]').content;
const base = new URL(document.querySelector('meta[name="checkin-base"]').content, window.location.origin);
const api = (path) => new URL('api/' + path, base);
let busy = false;
let latest = null;
const dialog = byId('new-dialog');
let map, pin;
function mapVisible() {
  if (!map) return false;
  const box = byId('event-map');
  const area = box.getBoundingClientRect();
  const tiles = [...box.querySelectorAll('img.leaflet-tile')].filter(t => {
    const r = t.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.left < area.right && r.right > area.left
      && r.top < area.bottom && r.bottom > area.top;
  });
  return tiles.length > 0 && tiles.every(t => t.complete && t.naturalWidth > 0);
}
function explainMap() {
  byId('map-status').textContent = mapVisible() ? '' : 'Aguardando as ruas carregarem para conferir o ponto.';
}

const cityCenter = [-23.5505, -46.6333]; // city overview, never a selected point

function readPoint() {
  const fields = byId('point').value.split(',').map(x => x.trim());
  const valid = fields.length === 2 && fields.every(x => /^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(x));
  if (!valid) return null;
  const [lat, lng] = fields.map(Number);
  return Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? [lat,lng] : null;
}
function markPoint(latlng, zoom = false) {
  const lat = Number(latlng.lat), lng = Number(latlng.lng);
  if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) return;
  byId('point').value = lat.toFixed(7) + ', ' + lng.toFixed(7);
  byId('point-error').textContent = ''; byId('point').removeAttribute('aria-invalid');
  byId('point-label').textContent = 'Ponto marcado. Confira no mapa antes de confirmar.';
  if (!map) return;
  if (!pin) pin = window.L.circleMarker([lat,lng], {
    radius:9, color:'#141414', weight:3, fillColor:'#87db9e', fillOpacity:1, interactive:false
  }).addTo(map);
  else pin.setLatLng([lat,lng]);
  if (zoom) map.setView([lat,lng], 18);
}
function showPlace(location = null, saved = false) {
  if (busy || latest?.connection_ready === false) return;
  const form = byId('new');
  form.reset();
  byId('name').value = location?.name ?? '';
  byId('address').value = location?.address ?? '';
  byId('remember').checked = saved;
  byId('point').value = '';
  byId('coordinates').open = false;
  byId('point-error').textContent = ''; byId('point').removeAttribute('aria-invalid');
  byId('point-label').textContent = 'Nenhum ponto marcado.';
  notice('', false, true);
  form.hidden = false; dialog.showModal();
  if (!window.L) {
    if (location) markPoint({lat:location.latitude,lng:location.longitude});
    byId('map-status').textContent = 'Mapa indisponível. Feche e reabra o painel para tentar novamente.';
    return;
  }
  if (!map) {
    map = window.L.map(byId('event-map'),{maxZoom:19,attributionControl:true,worldCopyJump:true,scrollWheelZoom:false});
    map.attributionControl.setPrefix(false);
    const tiles = window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
      maxZoom:19,noWrap:true,referrerPolicy:'origin',attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
    }).addTo(map);
    tiles.on('tileerror', () => { byId('map-status').textContent = 'Algumas ruas não carregaram. Aguarde antes de marcar o ponto.'; });
    tiles.on('load tileload', explainMap);
    map.on('moveend zoomend', explainMap);
    map.on('click', (e) => { if (!busy && mapVisible()) markPoint(map.wrapLatLng(e.latlng)); });
  }
  if (pin) { pin.remove(); pin = null; }
  map.invalidateSize();
  const seed = location ?? latest?.active;
  map.setView(seed ? [seed.latitude,seed.longitude] : cityCenter, location ? 18 : seed ? 14 : 12);
  if (location) markPoint({lat:location.latitude,lng:location.longitude});
  explainMap();
  window.requestAnimationFrame?.(() => { map.invalidateSize(); explainMap(); });
}
byId('map-center').addEventListener('click', () => {
  if (!busy && mapVisible()) markPoint(map.wrapLatLng(map.getCenter()));
});
byId('preview-coordinates').addEventListener('click', () => {
  const value = readPoint();
  if (!value) { byId('point-error').textContent = 'Confira as coordenadas.'; return; }
  markPoint({lat:value[0],lng:value[1]}, true);
});
byId('inspect-active').addEventListener('click', () => {
  if (latest?.active) showPlace(latest.active);
});

function notice(message, error = false, contextual = false) {
  const target = byId(contextual ? 'dialog-notice' : 'notice');
  target.textContent = message;
  target.classList.toggle('error', error);
}
function controls() {
  document.querySelectorAll('form button, #saved button').forEach(b => { b.disabled = busy; });
  byId('open-new').disabled = busy || !latest || latest.connection_ready === false;
  byId('end').disabled = busy || latest?.connection_ready === false || !(latest?.active || latest?.pending);
  byId('retry').disabled = busy;
  byId('inspect-active').disabled = busy;
  byId('map-center').disabled = busy || !window.L;
  byId('open-notice').disabled = busy || !latest?.notices_enabled || !latest?.notice_remaining || (latest?.notice_history ?? []).some(x => x.status === 'pending' && x.created > Date.now()/1000-86400);
  byId('reconcile-notices').disabled = busy;
  byId('individual-prepare').disabled=busy || !latest?.connection_ready || !!latest?.individual_prepared;
  byId('individual-count').disabled=busy || !latest?.individual_prepared;
}
function render(data) {
  latest = data;
  byId('mode').textContent = data.mode === 'google' ? (data.connection_ready === false ? 'Google desconectado' : 'Google Wallet') : 'Simulação — não envia ao Google';
  const setup = byId('wallet-setup');
  if (setup) {
    setup.hidden = data.connection_ready !== false;
    byId('wallet-retry').hidden = !data.credential_installed;
  }
  const confirmed = data.active?.name ?? 'Nenhuma loja pop-up ativa';
  byId('active').textContent = data.pending ? 'Não confirmado · ' + confirmed : confirmed;
  byId('active-address').textContent = data.active?.address ?? '';
  byId('active-address').hidden = !data.active?.address;
  byId('inspect-active').hidden = !data.active;
  byId('retry').hidden = !data.pending;
  byId('end').hidden = !data.active && !data.pending;
  const saved = byId('saved'), selected = document.activeElement?.dataset?.favorite;
  const options = Object.entries(data.favorites);
  byId('empty').hidden = options.length > 0;
  byId('empty').textContent = 'Nenhum local salvo. Você pode guardar um ao criar o primeiro check-in.';
  const rows = options.map(([key, location]) => {
    const li = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button'; button.dataset.favorite = key;
    const name = document.createElement('span'); name.textContent = location.name;
    const action = document.createElement('span'), active = location.name === data.active?.name
      && location.latitude === data.active?.latitude && location.longitude === data.active?.longitude;
    action.textContent = active ? 'Ativo · Ver no mapa' : 'Ver no mapa';
    button.setAttribute('aria-label', 'Ver no mapa: ' + location.name);
    button.addEventListener('click', () => showPlace(location, true));
    name.className = 'loc-name';
    if (location.address) {
      const address = document.createElement('span');
      address.textContent = location.address; name.append(address);
    }
    button.append(name, action); li.append(button); return li;
  });
  saved.replaceChildren(...rows);
  if (selected) rows.find(row => row.firstChild.dataset.favorite === selected)?.firstChild.focus();
  renderNotices(data);
  byId('individual-section').hidden=data.mode!=='google';
  byId('individual-prepare').hidden=!!data.individual_prepared;
  byId('individual-mode').textContent=data.individual_prepared?'Destino automático. Novos avisos coletivos destinados aos cartões individuais.':'Emissão ainda não preparada';
  controls();
}
async function read() {
  const r = await fetch(api('state'), {cache:'no-store'});
  if (!r.ok) throw new Error('Não consegui conectar ao painel.');
  render(await r.json());
}
async function submit(payload, done, contextual = false) {
  if (busy || !latest) return;
  busy = true;
  controls(); notice('Salvando…', false, contextual);
  try {
    const r = await fetch(api('checkin'), {method:'POST',
      headers:{'Content-Type':'application/json', 'X-Checkin-Token':token}, body:JSON.stringify(payload)});
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || 'Não consegui confirmar a mudança.');
    render(data);
    if (contextual) { dialog.close(); byId('new').reset(); byId('point-label').textContent = 'Nenhuma posição selecionada.'; }
    notice(done);
  } catch (e) {
    await read().catch(() => {});
    notice(e.message || 'Não consegui confirmar a mudança.', true, contextual);
  } finally { busy = false; controls(); }
}
byId('open-new').addEventListener('click', () => showPlace());
dialog.addEventListener('ds-close-request', (e) => { if (busy) e.preventDefault(); });
dialog.addEventListener('ds-close', () => { byId('new').hidden = true; });
byId('point').addEventListener('input', () => {
  byId('point-error').textContent = ''; byId('point').removeAttribute('aria-invalid');
  if (pin) { pin.remove(); pin = null; }
  byId('point-label').textContent = 'Coordenadas alteradas. Use Mostrar no mapa para conferir.';
});
byId('new').addEventListener('submit', (e) => {
  e.preventDefault();
  const value = readPoint();
  if (!value) { notice('Marque o ponto no mapa antes de continuar.', true, true); return; }
  if (!mapVisible() || !pin || !map.getBounds().contains(pin.getLatLng())) {
    notice('Confira o pino com as ruas visíveis antes de confirmar.', true, true); return;
  }
  const [latitude, longitude] = value, onlySave = e.submitter?.id === 'save';
  const address = byId('address').value.trim();
  submit({action:onlySave?'save':'new', name:byId('name').value, latitude, longitude,
          remember:byId('remember').checked, ...(address ? {address} : {})},
    onlySave ? 'Local salvo sem ativar.' : 'Local confirmado.', true);
});
byId('end').addEventListener('click', () => submit({action:'end'}, 'Check-in encerrado.'));
byId('retry').addEventListener('click', () => submit({action:'retry'}, 'Alteração confirmada.'));
async function connectWallet(retry) {
  if (busy) return;
  const message = byId('wallet-feedback');
  const input = byId('wallet-file');
  busy = true; controls();
  message.textContent = 'Verificando o cartão no Google…';
  try {
    let body = {retry:true};
    if (!retry) {
      const file = input.files?.[0];
      if (!file || file.size > 15000) throw new Error('Selecione o arquivo JSON da conta de serviço (até 15 KB).');
      try { body = {credential:JSON.parse(await file.text())}; }
      catch (_) { throw new Error('Arquivo JSON inválido.'); }
    }
    const r = await fetch(api('connect'), {method:'POST', headers:{'Content-Type':'application/json','X-Checkin-Token':token}, body:JSON.stringify(body)});
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || 'Não consegui conectar o Google Wallet.');
    render(data); input.value = '';
    notice('Google Wallet conectado. O cartão existente foi confirmado.');
  } catch(e) {
    message.textContent = e.message || 'Não consegui conectar o Google Wallet.';
  } finally { busy = false; controls(); }
}
byId('wallet-connection')?.addEventListener('submit', (e) => { e.preventDefault(); connectWallet(false); });
byId('wallet-retry')?.addEventListener('click', () => connectWallet(true));
const noticeDialog=byId('notice-dialog');
let reviewed=null, noticeId=null;
const newNoticeId=()=>Array.from(window.crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
const categoryNames={local:'Onde estamos',promocao:'Promoções',site:'Novidades da loja'};
const formatTime=sec=>new Date(sec*1000).toLocaleString('pt-BR');
function renderNotices(data) {
  const h=data.notice_history ?? [];
  byId('notice-quota').textContent=data.notices_enabled ? (data.notice_remaining ?? 0)+' de 3 envios disponíveis neste destino (janela móvel de 24h; Google pode limitar)' : 'Conecte o Google Wallet real para enviar.';
  byId('notice-destination').textContent=data.individual_prepared?'Destino: todos os cartões individuais novos.':'Destino: cartão compartilhado anterior.';
  byId('notice-empty').hidden=h.length>0;
  byId('reconcile-notices').hidden=!h.some(x=>x.status==='pending');
  byId('notice-history').replaceChildren(...h.map(x=>{
    const row=document.createElement('li'), title=document.createElement('strong'), details=document.createElement('p'), body=document.createElement('p');
    title.textContent=x.title;
    details.className='minor';details.textContent=(categoryNames[x.category]??x.category)+' · '+formatTime(x.created)+' · '+({individual:'Cartões individuais',legacy:'Cartão antigo'}[x.target]??'Destino não identificado')+' · '+({sent:'Confirmado no Google',pending:'Sem confirmação — não reenvie',refused:'Recusado pelo Google'}[x.status]??x.status);
    body.textContent=x.body;row.append(title,details,body);return row;
  }));
}
function localDateInput(d) {
  const p=n=>String(n).padStart(2,'0');
  return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(d.getHours())+':'+p(d.getMinutes());
}
function noticeFeedback(text,error=false) {
  const el=byId('notice-form-feedback');el.textContent=text;el.classList.toggle('error',error);
}
function fillLocation() {
  const a=latest?.active;
  if(!a || latest?.pending) {noticeFeedback('Ative e confirme um local antes de usar o preenchimento automático.',true);return;}
  reviewed=null;byId('notice-preview').hidden=true;
  byId('notice-title').value='Hoje você encontra a UmDoisLab!';
  const hours=byId('notice-hours').value.trim();
  byId('notice-body').value='Você encontra a UmDoisLab em '+a.name+(a.address?' — '+a.address:'')+(hours?' · '+hours:'')+'. Venha nos visitar!';
  noticeFeedback('');
}
function categoryChanged() {
  const c=byId('notice-category').value;
  byId('notice-location-fields').hidden=c!=='local';
  byId('notice-place').textContent=latest?.active && !latest?.pending?'Local ativo: '+latest.active.name:'Nenhum local confirmado. Você pode escrever o aviso manualmente.';
  byId('use-active').disabled=!latest?.active || !!latest?.pending;
}
byId('open-notice').addEventListener('click',()=>{
  if(busy || !latest?.notices_enabled || !latest.notice_remaining) return;
  reviewed=null;noticeId=newNoticeId();
  byId('notice-form').reset();
  byId('notice-category').value='local';byId('notice-title').value='';byId('notice-body').value='';byId('notice-hours').value='';
  byId('notice-expiry').value=localDateInput(new Date(Date.now()+4*3600000));
  byId('notice-preview').hidden=true;byId('notice-form').hidden=false;
  categoryChanged();noticeFeedback('');noticeDialog.showModal();
});
byId('notice-category').addEventListener('change',categoryChanged);
byId('use-active').addEventListener('click',fillLocation);
for(const id of ['notice-category','notice-title','notice-body','notice-expiry','notice-hours']) {
  byId(id).addEventListener('input',()=>{reviewed=null;byId('notice-preview').hidden=true;});
}
byId('notice-form').addEventListener('submit',e=>{
  e.preventDefault();if(busy)return;
  const title=byId('notice-title').value.trim(),body=byId('notice-body').value.trim(), expires=Math.floor(new Date(byId('notice-expiry').value).getTime()/1000);
  if(!title || !body || !Number.isFinite(expires) || expires<=Date.now()/1000 || expires>Date.now()/1000+7*86400){noticeFeedback('Confira título, mensagem e validade (até sete dias).',true);return;}
  reviewed={action:'send',id:noticeId,category:byId('notice-category').value,title,body,expires,confirmed:true};
  byId('preview-title').textContent=title;byId('preview-body').textContent=body;byId('preview-expiry').textContent='Visível até '+formatTime(expires);
  byId('notice-preview').hidden=false;noticeFeedback('');byId('send-notice').focus();
});
byId('edit-notice').addEventListener('click',()=>{reviewed=null;byId('notice-preview').hidden=true;byId('notice-title').focus();});
noticeDialog.addEventListener('ds-close-request',e=>{if(busy)e.preventDefault();});
noticeDialog.addEventListener('ds-close',()=>{byId('notice-form').hidden=true;reviewed=null;});
async function sendOrReconcile(payload) {
  if(busy || !latest?.notices_enabled) return;
  busy=true;controls();noticeFeedback('Conferindo com o Google…');
  byId('send-feedback').textContent='Conferindo com o Google…';
  try {
    const res=await fetch(api('notice'),{method:'POST',headers:{'Content-Type':'application/json','X-Checkin-Token':token},body:JSON.stringify(payload)});
    const data=await res.json();if(!res.ok)throw new Error(data.error||'Envio não confirmado.');
    render(data);
    const row=payload.action==='send'?data.notice_history.find(x=>x.id==='umdoislab-'+payload.id):null;
    const feedback=payload.action==='reconcile'?'Histórico atualizado.':row?.status==='sent'?'Aviso confirmado no Google. A entrega depende das notificações de cada cliente.':'Aviso sem confirmação. Confira o histórico; não reenvie.';
    byId('send-feedback').textContent=feedback;
    if(payload.action==='send'){noticeDialog.close();reviewed=null;}
  } catch(e) {
    await read().catch(()=>{});noticeFeedback(e.message,true);byId('send-feedback').textContent=e.message;
    // Nothing is sent automatically after an ambiguous outcome.
    reviewed=null;byId('notice-preview').hidden=true;
    if(latest?.notice_history?.some(x=>x.status==='pending'))noticeDialog.close();
    else if(payload.action==='send' && latest?.notice_history?.some(x=>x.id==='umdoislab-'+payload.id && x.status==='refused')) noticeId=newNoticeId();
  } finally{busy=false;controls();}
}
byId('send-notice').addEventListener('click',()=>{if(reviewed)sendOrReconcile(reviewed);});
byId('reconcile-notices').addEventListener('click',()=>sendOrReconcile({action:'reconcile'}));
async function individual(payload=null) {
  if(busy || !latest?.connection_ready)return;
  busy=true;controls();byId('individual-feedback').textContent='Conferindo com o Google…';
  try{
    const opts=payload?{method:'POST',headers:{'Content-Type':'application/json','X-Checkin-Token':token},body:JSON.stringify(payload)}:{cache:'no-store'};
    const r=await fetch(api('individual'),opts),data=await r.json();
    if(!r.ok)throw new Error(data.error||'Não confirmado.');
    byId('individual-total').textContent=Number.isInteger(data.saved_objects)?data.saved_objects+' cartões salvos':'—';
    byId('individual-feedback').textContent=data.prepared?'Contagem confirmada pelo Google.':'Emissão ainda não preparada.';
    await read();
  } catch(e){byId('individual-feedback').textContent=e.message;await read().catch(()=>{});}
  finally{busy=false;controls();}
}
byId('individual-prepare').addEventListener('click',()=>individual({action:'prepare'}));
byId('individual-count').addEventListener('click',()=>individual());
controls(); read().catch(e => notice(e.message, true));
