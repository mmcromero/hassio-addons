import {readFileSync} from "node:fs";
import {describe,it,expect} from "vitest";
import {OPENBAO_PANEL_PATH,vaultSummary} from "../src/vault-summary.mjs";
import {readOwnerInventory} from "../server/inventory-read.mjs";

const verified={state:"verified"}, checked={checked:true};
describe("estado e acesso ao cofre",()=>{
 it("não confunde falha de conexão ou escrita indisponível com cofre bloqueado",()=>{
  expect(vaultSummary({write_enabled:false},{state:"connection_failed"},checked)).toMatchObject({title:"Não foi possível confirmar o estado do cofre",showLink:true});
  expect(vaultSummary({write_enabled:false},verified,checked).title).not.toBe("Cofre bloqueado");
 });
 it("orienta desbloqueio só com estado confirmado e abre a rota estável",()=>{
  expect(vaultSummary({vault_state:"locked",write_enabled:false},verified,checked)).toMatchObject({title:"Cofre bloqueado",showLink:true});
  expect(vaultSummary({vault_state:"locked"},verified,{loading:true}).showLink).toBe(false);
  expect(OPENBAO_PANEL_PATH).toBe("/app/45c28620_openbao");
  expect(readFileSync(new URL("../src/main.ts",import.meta.url),"utf8")).toContain('link.target="_top"');
 });
 it("não pede para abrir o OpenBao quando o cofre está disponível",()=>{
  expect(vaultSummary({write_enabled:true},verified,checked)).toMatchObject({title:"Cofre disponível",showLink:false});
 });
 it("aceita só estados documentados do inventário",async()=>{
  const read=vault_state=>readOwnerInventory({ownerInventory:async()=>({status:200,data:{credentials:[],write_enabled:false,vault_state}})},"a".repeat(32));
  expect((await read("locked")).status.vault_state).toBe("locked");
  expect((await read("<script>")).status).not.toHaveProperty("vault_state");
 });
});
