/* Isolated exact production function, no provider/browser network. */
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync(path.join(__dirname,'..','interface-ui.js'),'utf8');
const fn=src.slice(src.indexOf('  function initSenderProfiles'),src.indexOf('  function initInboxRefresh'));
(async()=>{
  for(const scenario of ['clipboard','denied','unavailable','failed']){
    let click,select='',copied='',feedback={textContent:''},id={textContent:'17559000000000001'},announced='';
    const selection={removeAllRanges(){select='';},addRange(r){select=r.value;}};
    const row={querySelector(q){return q==='[data-sender-id]'?id:feedback;}};
    const button={closest(){return row;},addEventListener(k,fn){assert.equal(k,'click');click=fn;}};
    const root={querySelectorAll(q){return q==='[data-copy-sender-id]'?[button]:[];}};
    const box={window:{getSelection(){return selection;}},navigator:scenario==='unavailable'?{}:{clipboard:{async writeText(s){if(scenario!=='clipboard')throw new Error('denied');copied=s;}}},
      document:{createRange(){return {selectNodeContents(n){this.value=n.textContent;}};},execCommand(command){assert.equal(command,'copy');if(scenario==='failed')return false;copied=select;return true;}},
      announce(s){announced=s;},root};
    vm.runInNewContext(fn+'\ninitSenderProfiles(root)',box);
    await click();
    if(scenario==='failed'){assert.equal(select,id.textContent);assert.match(feedback.textContent,/Selecione o ID/);}
    else{assert.equal(copied,id.textContent);assert.equal(feedback.textContent,'ID copiado.');}
    assert.equal(announced,feedback.textContent);assert.equal(id.textContent,'17559000000000001');
  }
  console.log('PASS exact JS clipboard success, denied, unavailable, manual fallback; ID preserved.');
})().catch(e=>{console.error(e);process.exitCode=1;});
