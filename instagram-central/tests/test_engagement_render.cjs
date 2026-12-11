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
  select.value='';
  const root=node(); root.dataset.endpoint='/panel/insights/data';
  const bySelector={'select':select,'[data-engagement-refresh]':button,'[data-engagement-status]':status,
      '[data-engagement-check]':checked,'[data-engagement-metrics]':grid};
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
      replaceChildren(...args){this.children=args;},addEventListener(name,fn){this.events[name]=fn;}};
  }
  const grid=node(), status=node(), checked=node(), button=node(), select=node(), root=node();
  select.value=''; root.dataset.endpoint='/panel/insights/data';
  const nodes={'select':select,'[data-engagement-refresh]':button,'[data-engagement-status]':status,
    '[data-engagement-check]':checked,'[data-engagement-metrics]':grid};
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
