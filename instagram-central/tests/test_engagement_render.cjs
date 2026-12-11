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
    setInterval:fn=>callbacks.push(fn),setTimeout:()=>{},structuredClone});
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
