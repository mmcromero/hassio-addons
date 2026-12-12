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
    return { style:{}, children:[], textContent:'', dataset:{}, draws:0, namespaceURI:'svg',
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
    return {style:{},children:[],textContent:'',dataset:{},events:{},append(...args){this.children.push(...args);},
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

test('account view renders the static panel order with live data', async () => {
  const source=readFileSync('interface-ui.js','utf8');
  const start=source.lastIndexOf("(() => {\n  function start() {\n    const root = document.querySelector('[data-engagement]');");
  assert(start >= 0);
  function node() {
    return { style:{}, attrs:{}, children:[], textContent:'', dataset:{}, events:{}, namespaceURI:'svg',
      append(...args){this.children.push(...args);},
      replaceChildren(...args){this.children=args;},
      setAttribute(k,v){this.attrs[k]=v;}, addEventListener(name,fn){this.events[name]=fn;} };
  }
  const grid=node(), status=node(), checked=node(), button=node(), select=node(),
    postBox=node(), readingsBox=node(), firstHourBox=node(), breakdownsBox=node(),
    demographicsBox=node(), sourceBox=node(), root=node();
  select.value='';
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
    metrics:{},
    header:{handle:'@umdoislab',displayName:'UmDoisLab',
      title:'Painel do Instagram · UmDoisLab',
      phrase:'Da rua para o laboratório. Do laboratório para as suas mãos.',
      bio:null,accountType:null,following:null,posts:null,followers:null,
      website:'https://umdoislab.com.br'},
    kpis:[
      {key:'followers',label:'Seguidores',value:null,delta:null,windowDays:null,
        state:'unavailable',note:'O Instagram não retornou esse dado — o coletor não lê follower_count.'},
      {key:'views',label:'Views',value:500,delta:25.0,windowDays:7,state:'ok',
        note:'Total dos últimos 7 dias.'},
      {key:'viewers',label:'Viewers (estimado)',value:420,delta:110.0,windowDays:28,
        state:'ok',note:'Parcial: 3 de 28 dias com dados.'},
      {key:'interactions',label:'Interações de conteúdo',value:90,delta:50.0,
        windowDays:7,state:'ok',note:'Total dos últimos 7 dias.'},
      {key:'profileViews',label:'Visitas ao perfil',value:80,delta:60.0,windowDays:28,
        state:'ok',note:null},
      {key:'netFollowers',label:'Seguidores líquidos',value:null,delta:null,
        windowDays:null,state:'unavailable',note:'O Instagram não retornou esse dado.'},
    ],
    comparison:{rows:[
      {key:'views',label:'Views',current:500,previous:400,windowDays:7},
      {key:'viewers',label:'Viewers (estimado)',current:420,previous:200,windowDays:28},
      {key:'interactions',label:'Interações de conteúdo',current:90,previous:60,windowDays:7},
      {key:'profileViews',label:'Visitas ao perfil',current:80,previous:50,windowDays:28},
      {key:'netFollowers',label:'Seguidores líquidos',current:null,previous:null,windowDays:null},
    ],engagementRate:{current:75.0,previous:null,note:'Interações dos últimos 7 dias ÷ alcance dos últimos 7 dias.'},
      context:'Último post no feed: 23/03/1970. Histórico de 28 dias incompleto.'},
    splits:{
      followerType:{available:true,rows:[
        {label:'Seguidores',value:600,share:60.0},
        {label:'Não seguidores',value:400,share:40.0}],base:1000,reason:null,note:null},
      viewsByContent:{available:true,rows:[
        {label:'Carrossel',value:900,share:75.0},
        {label:'Stories',value:300,share:25.0}],base:1200,reason:null,
        note:'Só publicações feitas pela Central.'},
      interactionsByContent:{available:true,rows:[
        {label:'Carrossel',value:23,share:100.0}],base:23,reason:null,
        note:'Só publicações feitas pela Central.'},
    },
    topContent:{available:true,rows:[
      {label:'Capas',format:'carousel',publishedAt:7000000,
        permalink:'https://www.instagram.com/p/ABC/',views:900,since:7580801},
      {label:'Story Quem Somos',format:'story',publishedAt:8100000,permalink:null,
        views:300,since:8100000}],reason:null,note:'Só publicações feitas pela Central.'},
    bestPosts:{available:true,rows:[{label:'Capas',format:'carousel',
      publishedAt:7000000,permalink:'https://www.instagram.com/p/ABC/',views:1000,
      interactions:30,likes:20,comments:3,shares:4,saved:2,reposts:1,
      profileVisits:17,profileLinksTaps:5}],reason:null,
      note:'Views vitalícias guardadas pela Central.'},
    bestTime:{available:false,reason:'O Instagram não retornou esse dado — a API da Meta não entrega seguidores online nem melhor horário para postar.'},
    audience:{available:true,source:'followers',timeframe:'this_month',
      age:{'25-34':58,'35-44':24},gender:{M:69,F:31},country:{BR:97,ES:1},
      city:{'São Paulo':26,'Rio de Janeiro':4},reason:null},
    retomada:{available:false,reason:'O plano da retomada vive no workspace da Central (campanhas/roadmap); o backend de Engajamento não tem leitura desse workspace.'},
    footer:{text:'Fonte dos dados: API da Meta (ao vivo) + dados alimentados pela Clit quando a API não entrega.'}};
  async function fetch(url, opts) {
    return {ok:true,json:async()=>opts.method==='POST'?{request:'fresh'}:structuredClone(cache)};
  }
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  vm.runInNewContext(source.slice(start),{document,fetch,Intl,AbortController,URLSearchParams,
    setInterval:()=>{},setTimeout:()=>{},clearTimeout:()=>{},structuredClone});
  await flush();
  const texts=(el)=>[el.textContent||'',...(el.children||[]).flatMap(texts)].join(' ');
  const view=texts(grid);
  const matching = (el, cls) => [
    ...(el.attrs?.class?.split(' ').includes(cls) ? [el] : []),
    ...(el.children || []).flatMap(child => matching(child, cls)),
  ];
  const widths = matching(grid, 'engagement-fill').map(el => el.style.width);
  assert.deepEqual(widths, ['60%', '40%', '100%', '75%', '25%', '75%', '25%',
    '71%', '29%', '69%', '31%', '87%', '13%']);
  assert.deepEqual(matching(grid,'engagement-gender-bars')[0].children.map(el=>el.children.map(n=>n.textContent).filter(Boolean).join(' ')), ['Homens 69,0%', 'Mulheres 31,0%']);

  assert.match(view,/@\s*umdoislab/);
  assert.match(view,/Painel do Instagram · UmDoisLab/);
  assert.match(view,/Da rua para o laboratório/);
  assert.match(view,/Seguindo\s+Indisponível/);
  assert.match(view,/Publicações\s+Indisponível/);
  assert.match(view,/umdoislab\.com\.br/);
  assert.match(view,/Números de\s+destaque/);
  assert.match(view,/Views · 7 dias\s+500/);
  assert.match(view,/25,0% vs\. período anterior/);
  assert.match(view,/Viewers \(estimado\) · 28 dias\s+420/);
  assert.match(view,/110,0% vs\. período anterior/);
  assert.match(view,/Parcial: 3 de 28 dias/);
  assert.match(view,/Comparação com o período\s+anterior/);
  assert.match(view,/Taxa de engajamento da conta/);
  assert.match(view,/Contexto: Último post no feed/);
  assert.match(view,/Views por tipo de seguidor/);
  assert.match(view,/Seguidores\s+600 • 60,0%/);
  assert.match(view,/Interações por tipo de conteúdo/);
  assert.match(view,/Carrossel\s+23 • 100,0%/);
  assert.match(view,/Views por tipo de conteúdo/);
  assert.match(view,/Stories\s+300 • 25,0%/);
  assert.match(view,/Top conteúdo por\s+Views/);
  assert.match(view,/Capas/);
  assert.match(view,/900\s+views\s+•\s+75,0% do top 5/);
  assert.match(view,/300\s+views\s+•\s+25,0% do top 5/);
  assert.match(view,/Melhores posts do\s+feed/);
  assert.match(view,/1\.000\s+views/);
  assert.match(view,/Interações\s+30/);
  assert.match(view,/Curtidas\s+20/);
  assert.match(view,/Ver no Instagram/);
  assert.match(view,/Melhor horário para\s+postar/);
  assert.match(view,/não entrega seguidores online/);
  assert.match(view,/Público/);
  assert.match(view,/25-34 anos\s+70,7%/);
  assert.match(view,/Homens\s+69,0%/);
  assert.match(view,/São Paulo\s+86,7%/);
  assert.match(view,/Brasil\s+99,0%/);
  assert.match(view,/Retomada do\s+Instagram/);
  assert.match(view,/workspace/);
  assert.match(view,/Fonte dos dados: API da Meta/);
  const order=['Números de  destaque','Comparação com o período  anterior',
    'Top conteúdo por  Views','Melhores posts do  feed','Melhor horário para  postar',
    'Público','Retomada do  Instagram','Fonte dos dados'];
  let at=-1;
  for (const title of order) {
    const found=view.indexOf(title);
    assert(found > at, title + ' fora de ordem');
    at=found;
  }
  for (const box of [postBox,firstHourBox,breakdownsBox,demographicsBox,readingsBox,sourceBox])
    assert.equal(texts(box), '');
});

test('prototype sections render post card, totals, first hour, donut and demographics', async () => {
  const source=readFileSync('interface-ui.js','utf8');
  const start=source.lastIndexOf("(() => {\n  function start() {\n    const root = document.querySelector('[data-engagement]');");
  assert(start >= 0);
  function node() {
    return { style:{}, children:[], textContent:'', dataset:{}, events:{}, namespaceURI:'svg',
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

test('bar width equals the displayed percentage in every post section', async () => {
  const source=readFileSync('interface-ui.js','utf8');
  const start=source.lastIndexOf("(() => {\n  function start() {\n    const root = document.querySelector('[data-engagement]');");
  assert(start >= 0);
  function node() {
    return { style:{}, children:[], textContent:'', dataset:{}, events:{}, attrs:{}, namespaceURI:'svg',
      append(...args){this.children.push(...args);},
      replaceChildren(...args){this.children=args;},
      setAttribute(k,v){this.attrs[k]=v;},
      addEventListener(name,fn){this.events[name]=fn;} };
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
  // Dados reais alimentados do Capas (07:15) e do Porta Beck (07:26).
  const capas={configured:true,state:'ready',lastSuccessfulCheck:80,csrf:'synthetic',
    post:{label:'Capas p/ Isqueiros',format:'carousel',publishedAt:70,
      permalink:'https://www.instagram.com/p/Dg0s1skCbp0/',products:[]},
    totals:{totalInteractions:28,engagementRate:2.5},
    firstHour:{buckets:[157,186,163,87],publishedAt:70,source:'clit',fedAt:1797070545},
    followers:{available:true,followers:1001,nonFollowers:16,base:1017,unit:'count',
      source:'clit',fedAt:1797070545},
    source:{available:true,values:{feed:1001,stories:96,profile:9},unit:'count',base:1106,
      source:'clit',fedAt:1797070545},
    demographics:{available:true,source:'clit',fedAt:1797070545,origin:'post',unit:'percent',
      age:{'25-34':60.4,'35-44':17.6,'18-24':16.2,'45-54':3.9,'55-64':1.3,'13-17':0.4,'65+':0.3},
      gender:{M:70.9,F:29.1},
      country:{BR:97.6,PT:0.9,JP:0.4,DE:0.3,IE:0.2},reason:null},
    readings:[],
    metrics:{reach:{available:true,series:[[70,1117]]},
      viewers:{available:true,series:[[70,470]]},
      likes:{available:true,series:[[70,17]]},
      accounts_engaged:{available:true,series:[[70,20]]}}};
  const porta={...structuredClone(capas),
    post:{label:'Porta Beck',format:'carousel',publishedAt:70,
      permalink:'https://www.instagram.com/p/DgyIALVDDwC/',products:[]},
    firstHour:{buckets:[318,256,166,195],publishedAt:70,source:'clit',fedAt:1797071208},
    demographics:{available:true,source:'clit',fedAt:1797071208,origin:'post',unit:'percent',
      age:{'25-34':59.0,'35-44':19.0,'18-24':17.9,'45-54':3.0,'55-64':0.7,'65+':0.3,'13-17':0.0},
      gender:{M:65.0,F:35.0},
      country:{BR:96.9,PT:0.9,ES:0.3,DE:0.3,US:0.2},reason:null}};
  let cache=capas;
  async function fetch(url, opts) {
    return {ok:true,json:async()=>opts.method==='POST'?{request:'fresh'}:structuredClone(cache)};
  }
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  vm.runInNewContext(source.slice(start),{document,fetch,Intl,AbortController,URLSearchParams,
    setInterval:()=>{},setTimeout:()=>{},clearTimeout:()=>{},structuredClone});
  await flush();
  const fillWidths=(el)=>{
    const out=[];
    const walk=(n)=>{
      if (n.attrs && typeof n.attrs['class']==='string'
          && n.attrs['class'].includes('engagement-fill')) {
        assert.equal(n.attrs.style, undefined, 'CSP blocks setting the style attribute');
        const m=/^(\d+)%$/.exec(n.style.width||'');
        out.push(m?Number(m[1]):null);
      }
      (n.children||[]).forEach(walk);
    };
    walk(el);
    return out;
  };
  // Primeira hora do Capas, total 593: 157→26,5%, 186→31,4%, 163→27,5%, 87→14,7%.
  // Antes a barra usava o maior (186) como denominador: 87 ficava 47%.
  assert.deepEqual(fillWidths(firstHourBox),[26,31,27,15]);
  const descend = (el) => [el, ...(el.children || []).flatMap(descend)];
  const dots=descend(breakdownsBox).filter(n=>n.attrs?.class==='engagement-dot');
  assert.deepEqual(dots.map(n=>n.style.backgroundColor), ['#FFD400','#3d3d3d','#FFD400','#bfa100','#8a7a00']);
  assert(dots.every(n=>!n.attrs.style));
  // If only 60% of the base is reported, the source ring must leave 40% unfilled.
  cache={...capas,source:{...capas.source,values:{feed:30,stories:20,profile:10},base:100}};
  select.events.change(); await flush(); await flush();
  const chart=descend(breakdownsBox).find(n=>n.attrs?.['aria-label']==='Origem das views');
  assert.deepEqual(chart.children.slice(1).map(n=>{
    const [length,circ]=n.attrs['stroke-dasharray'].split(' ').map(Number);
    return Math.round(length/circ*100);
  }), [30,20,10]);

  // Idade (unit=percent, denominador 100): 60,4% tem 60% de largura, não 100%;
  // 0,3% e 0,4% ficam no traço mínimo de 2%. País igual: 97,6%→98, resto→2%.
  assert.deepEqual(fillWidths(demographicsBox),[60,18,16,4,2,2,2,71,29,98,2,2,2,2]);
  // Porta Beck: a faixa 13-17 tem 0,0% e a barra tem de ter largura 0, não 2%.
  cache=porta;
  select.value='b'.repeat(32);
  select.events['change']();
  await flush();
  await flush();
  const ageWidths=fillWidths(demographicsBox).slice(0,7);
  assert.deepEqual(ageWidths,[59,19,18,3,2,2,0]);
  const gender=descend(demographicsBox).find(n=>n.attrs?.class==='engagement-gender-bars');
  assert.deepEqual(fillWidths(gender),[65,35]);
  assert.deepEqual(gender.children.map(n=>n.children[0].textContent),['Homens','Mulheres']);
  assert(gender.children.every(n=>!n.style.gridTemplateColumns), 'Rótulos alinhados aos de idade e país');

});
