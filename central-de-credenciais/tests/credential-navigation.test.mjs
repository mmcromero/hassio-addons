// @vitest-environment happy-dom
import {afterEach,expect,it,vi} from "vitest";
const item={id:"12345678-1234-4123-8123-123456789abc",name:"Solicitação fictícia",type:"other",credentialFormat:"",provider:"Fixture",service:"",purpose:"",account:"",scope:"",projectIds:[],consumers:[],environment:"teste",configLocation:"",vaultItemName:"",vaultItemId:"",vaultState:"not_stored",vaultVersion:0,expiresAt:"",status:"active",responsible:"Proprietário",rotationMethod:"",revokeUrl:"",notes:"",createdAt:"2026-12-05T12:00:00Z",updatedAt:"2026-12-05T12:00:00Z"};
const catalog=items=>({items,total:items.length,audit:[],integrity:"valid",centralMetadataWritesEnabled:true,centralSecretWritesEnabled:true,openBaoVerification:{state:"verified"},ownerInventoryStatus:{state:"ready",write_enabled:true}});
afterEach(()=>{vi.restoreAllMocks();document.body.replaceChildren();history.replaceState(null,"","/");});
async function boot(){
 vi.resetModules();history.replaceState(null,"","/");
 document.body.innerHTML='<nav id="central-navigation"></nav><main id="app"></main>';
 let response=catalog([item]);
 globalThis.fetch=vi.fn(async(url,init)=>{if(String(url).endsWith("/delete")&&init.method==="POST"){response=catalog([]);return {ok:true,json:async()=>({id:item.id,state:"deleted"})};}return {ok:true,json:async()=>response};});
 await import("../src/main.ts");
 await vi.waitFor(()=>expect(document.querySelector("[data-credential-cancel-request]")).not.toBeNull());
 return {setResponse:v=>response=v};
}
it("uma área de cada vez; navegação persiste; cancelar pedido vazio é explícito e usa API existente",async()=>{
 await boot();
 const nav=document.querySelector("#central-navigation");
 expect(document.querySelector("[data-central-view=catalogo]").hidden).toBe(false);
 expect(document.querySelector("[data-central-view=atividade]").hidden).toBe(true);
 nav.querySelector("[data-central-nav=solicitacoes]").click();
 expect(document.querySelector("[data-central-view=solicitacoes]").hidden).toBe(false);
 expect(document.querySelector("[data-central-view=catalogo]").hidden).toBe(true);
 document.querySelector("[data-credential-cancel-request]").click();
 const dialog=document.querySelector('dialog[aria-label="Cancelar solicitação"]');
 expect(dialog.open).toBe(true);
 expect(globalThis.fetch.mock.calls.filter(([url])=>String(url).endsWith("/delete"))).toHaveLength(0);
 [...dialog.querySelectorAll("button")].find(b=>b.textContent==="Cancelar solicitação").click();
 await vi.waitFor(()=>expect(document.querySelector("[data-credential-cancel-request]")).toBeNull());
 expect(document.querySelector("#central-navigation")).toBe(nav);
 expect(document.querySelector("[data-central-view=solicitacoes]").hidden).toBe(false);
});
it("consulta periódica sem mudanças não recria o documento nem o botão",async()=>{
 await boot();const existing=document.querySelector("[data-credential-assist]");
 window.dispatchEvent(new Event("focus"));
 await new Promise(r=>setTimeout(r,30));
 expect(document.querySelector("[data-credential-assist]")).toBe(existing);
});
