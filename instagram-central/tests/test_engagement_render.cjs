const { test } = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync}=require('node:fs');
const vm = require('node:vm');

test('unchanged metrics preserve SVG when cache metadata updates', async () => {
  const source=readFileSync('interface-ui.js','utf8');
  const start=source.lastIndexOf("(() => {\n  function start() {\n    const root = document.querySelector('[data-engagement]');");
  assert(start >= 0);
  const callbacks=[], loads=[];
  function node() {
    return { children:[], textContent:'', dataset:{}, draws:0, namespaceURI:'svg',
      append(...args){this.children.push(...args);}, setAttribute(){}, addEventListener(){},
      replaceChildren(...args){this.children=args; ++this.draws;} };
  }
  const grid=node(), status=node(), checked=node(), button=node(), select=node();
  const postBox=node(), readingsBox=node(), firstHourBox=node(), breakdownsBox=node(),
    demographicsBox=node();
  select.value='';
  const root=node(); root.dataset.endpoint='/panel/insights/data';
  const bySelector={'select':select,'[data-engagement-refresh]':button,'[data-engagement-status]':status,
      '[data-engagement-check]':checked,'[data-engagement-metrics]':grid,
      '[data-engagement-post]':postBox,'[data-engagement-readings]':readingsBox,
      '[data-engagement-first-hour]':firstHourBox,'[data-engagement-breakdowns]':breakdownsBox,
      '[data-engagement-demographics]':demographicsBox};
  root.querySelector=s=>bySelector[s];
  const document={readyState:'complete',hidden:false,querySelector:()=>root,createElement:node,
      createElementNS:node, addEventListener(){}};
  let cache={configured:true,state:'ready',lastSuccessfulCheck:80,csrf:'synthetic',
    metrics:{reach:{available:true,series:[[40,1],[50,2]]}}};
  async function fetch(url, opts) {
    loads.push(opts.method||'GET');
    return {ok:true,json:async()=>structuredClone(opts.method==='POST'?{request:'fresh'}:cache)};
  }
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  vm.runInNewContext(source.slice(start),{document,fetch,Intl,AbortController,URLSearchParams,
    setInterval:fn=>callbacks.push(fn),setTimeout:()=>{},clearTimeout:()=>{},structuredClone});
  await flush();
  assert.deepEqual(loads,['GET','POST']);
  const view=grid.children[0], svg=view.children.at(-1), before=grid.draws, firstCheck=checked.textContent;
  cache={...cache,lastSuccessfulCheck:380};
  callbacks[0]();
  await flush();
  assert.equal(grid.draws,before);
  assert.equal(grid.children[0].children.at(-1),svg);
  assert.notEqual(checked.textContent,firstCheck);
  cache.metrics.reach.series.push([60,3]);
  callbacks[0]();
  await flush();
  assert.equal(grid.draws,before+1);
  assert.notEqual(grid.children[0].children.at(-1),svg);
});

test('manual refresh gives visible feedback for account and post without sending a request without configuration', async () => {
  const source=readFileSync('interface-ui.js','utf8');
  const start=source.lastIndexOf("(() => {\n  function start() {\n    const root = document.querySelector('[data-engagement]');");
  const calls=[], fixtures=[];
  function node() {
    return {children:[],textContent:'',dataset:{},events:{},append(...args){this.children.push(...args);},
      replaceChildren(...args){this.children=args;},setAttribute(){},
      addEventListener(name,fn){this.events[name]=fn;}};
  }
  const grid=node(), status=node(), checked=node(), button=node(), select=node(), root=node();
  const postBox=node(), readingsBox=node(), firstHourBox=node(), breakdownsBox=node(),
    demographicsBox=node();
  select.value=''; root.dataset.endpoint='/panel/insights/data';
  const nodes={'select':select,'[data-engagement-refresh]':button,'[data-engagement-status]':status,
    '[data-engagement-check]':checked,'[data-engagement-metrics]':grid,
    '[data-engagement-post]':postBox,'[data-engagement-readings]':readingsBox,
    '[data-engagement-first-hour]':firstHourBox,'[data-engagement-breakdowns]':breakdownsBox,
    '[data-engagement-demographics]':demographicsBox};
  root.querySelector=s=>nodes[s];
  const document={readyState:'complete',hidden:false,querySelector:()=>root,createElement:node,addEventListener(){}};
  let configured=false, fail=false, request='queued';
  async function fetch(url, opts) {
    calls.push([url,opts.method||'GET']);
    return {ok:!(fail && opts.method==='POST'),json:async()=>opts.method==='POST'?{request}:
      {configured,state:'initial',csrf:'synthetic',metrics:{}}};
  }
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  vm.runInNewContext(source.slice(start),{document,fetch,Intl,AbortController,URLSearchParams,
    setInterval:fn=>fixtures.push(fn),setTimeout:()=>{},clearTimeout:()=>{}});
  await flush();
  for (const post of ['','0123456789abcdef0123456789abcdef']) {
    select.value=post;select.events.change();await flush();
    assert.equal(button.disabled,false);
    button.events.click();
    assert.equal(button.disabled,true);
    assert.equal(status.dataset.state,'working');
    fixtures[0]();
    await flush();
    assert.equal(button.disabled,false);
    assert.equal(status.dataset.state,'warning');
    assert.match(status.textContent,/Credencial de Insights não configurada/);
  }
  assert(!calls.some(([,method])=>method==='POST'));
  assert(calls.some(([url])=>url.includes('?post=')));
  configured=true;
  button.events.click();await flush();
  assert.equal(status.textContent,'Atualização solicitada…');
  assert.equal(button.disabled,true);
  fixtures[0]();await flush();
  fail=true;
  button.events.click();await flush();
  assert.equal(status.dataset.state,'warning');
  assert.match(status.textContent,/Não foi possível atualizar/);
  assert.equal(button.disabled,false);
  fail=false;
  request='not_configured';
  button.events.click();await flush();
  assert.match(status.textContent,/Credencial de Insights não configurada/);
  assert.equal(button.disabled,false);
});

test('prototype sections render post card, totals, first hour, donut and demographics', async () => {
  const source=readFileSync('interface-ui.js','utf8');
  const start=source.lastIndexOf("(() => {\n  function start() {\n    const root = document.querySelector('[data-engagement]');");
  assert(start >= 0);
  function node() {
    return { children:[], textContent:'', dataset:{}, events:{}, namespaceURI:'svg',
      append(...args){this.children.push(...args);},
      replaceChildren(...args){this.children=args;},
      setAttribute(){}, addEventListener(name,fn){this.events[name]=fn;} };
  }
  const grid=node(), status=node(), checked=node(), button=node(), select=node(),
    postBox=node(), readingsBox=node(), firstHourBox=node(), breakdownsBox=node(),
    demographicsBox=node(), sourceBox=node(), root=node();
  select.value='a'.repeat(32);
  root.dataset.endpoint='/panel/insights/data';
  const bySelector={'select':select,'[data-engagement-refresh]':button,
    '[data-engagement-status]':status,'[data-engagement-check]':checked,
    '[data-engagement-metrics]':grid,'[data-engagement-post]':postBox,
    '[data-engagement-readings]':readingsBox,'[data-engagement-first-hour]':firstHourBox,
    '[data-engagement-breakdowns]':breakdownsBox,'[data-engagement-demographics]':demographicsBox,
    '[data-engagement-source]':sourceBox};
  root.querySelector=s=>bySelector[s];
  const document={readyState:'complete',hidden:false,querySelector:()=>root,
    createElement:node,createElementNS:node,addEventListener(){}};
  const cache={configured:true,state:'ready',lastSuccessfulCheck:80,csrf:'synthetic',
    post:{label:'Porta Beck',format:'carousel',publishedAt:70,
      permalink:'https://www.instagram.com/p/DgyIALVDDwC/',
      products:[{number:'01',name:'Bender',note:''},
        {number:'02',name:'Cartucho 12',note:'cartucho de espingarda calibre 12'}]},
    totals:{totalInteractions:19,engagementRate:2.235294117647059},
    firstHour:{buckets:[318,256,165,111],publishedAt:70},
    followers:{available:true,followers:849,nonFollowers:1,base:850,reason:null},
    source:{available:false,reason:'A API da Meta não entrega a origem das views (Feed × Perfil), nem por post nem por conta.'},
    demographics:{available:true,source:'engaged_audience',timeframe:'this_month',
      age:{'25-34':58,'35-44':24},gender:{M:69,F:31},country:{BR:97,ES:1},reason:null},
    readings:[{title:'Ainda é a base',text:'99,9% das visualizações da conta nos últimos 7 dias são de seguidores.'},
      {title:'A primeira hora manda',text:'37,4% das views da primeira hora chegaram nos primeiros 15 minutos.'},
      {title:'Quem engaja tem 25-34 anos',text:'58,3% do público engajado da conta está na faixa de 25-34 anos.'}],
    metrics:{reach:{available:true,series:[[70,850]]},
      viewers:{available:true,series:[[70,850]],note:'Contas únicas que viram (estimado) — no app do Instagram aparece como Espectadores.'},
      likes:{available:true,series:[[70,17]]},
      accounts_engaged:{available:false,series:[],note:'A API da Meta não entrega contas engajadas por post — só da conta inteira.'}}};
  async function fetch(url, opts) {
    return {ok:true,json:async()=>opts.method==='POST'?{request:'fresh'}:structuredClone(cache)};
  }
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  vm.runInNewContext(source.slice(start),{document,fetch,Intl,AbortController,URLSearchParams,
    setInterval:()=>{},setTimeout:()=>{},clearTimeout:()=>{},structuredClone});
  await flush();
  const texts=(el)=>[el.textContent||'',...(el.children||[]).flatMap(texts)].join(' ');
  assert.match(texts(postBox),/Porta Beck/);
  assert.match(texts(postBox),/Cartucho 12/);
  assert.match(texts(postBox),/Ver o post no Instagram/);
  assert.match(texts(postBox),/Ver a primeira hora/);
  assert.match(texts(grid),/Interações/);
  assert.match(texts(grid),/Taxa de engajamento/);
  assert.match(texts(grid),/Espectadores/);
  assert.match(texts(grid),/Contas engajadas/);
  assert.match(texts(firstHourBox),/0–15 min\s+318/);
  assert.match(texts(firstHourBox),/45–60 min\s+111/);
  assert.match(texts(breakdownsBox),/Seguidores\s+849/);
  assert.match(texts(breakdownsBox),/Feed × Perfil/);
  assert.match(texts(demographicsBox),/25-34 anos\s+58/);
  assert.match(texts(demographicsBox),/Brasil\s+97/);
  assert.match(texts(readingsBox),/Ainda é a base/);
  assert.match(texts(readingsBox),/Quem engaja tem 25-34 anos/);
  assert.match(texts(sourceBox),/Fonte: API da Meta/);
  assert.match(texts(sourceBox),/Nada aqui é inventado/);
});
