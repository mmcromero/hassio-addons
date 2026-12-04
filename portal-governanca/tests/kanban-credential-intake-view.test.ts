import {describe,expect,it} from "vitest";
import {kanbanCredentialIntakePanel,mountKanbanCredentialIntake} from "../src/kanban-credential-intake";

const base={items:[],total:0,audit:[],integrity:"valid" as const};

describe("painel manual de credenciais Kanban",()=>{
 it("identifica OAuth existente sem solicitar token e nomeia os dois PATs",()=>{
  const html=kanbanCredentialIntakePanel(base);
  expect(html).toContain("OAuth ChatGPT → MCP Kanban");
  expect(html).toContain("Já configurada");
  expect(html).toContain("GitHub PAT positivo — Kanban G6");
  expect(html).toContain("GitHub PAT negativo — Kanban G6");
  expect(html).toContain("repo + project");
  expect(html).toContain("project (sem repo)");
  expect(html.match(/data-kanban-secret/g)).toHaveLength(2);
  expect(html.match(/data-kanban-secret[^>]*disabled/g)).toHaveLength(2);
 });
 it("só mostra campos de senha quando a escrita segura do OpenBao está disponível",()=>{
  const disabled=kanbanCredentialIntakePanel(base);
  expect(disabled).toContain("não cole o token enquanto estiverem desabilitados");
  expect(disabled.match(/data-kanban-secret/g)).toHaveLength(2);
  expect(disabled.match(/data-kanban-secret[^>]*disabled/g)).toHaveLength(2);
  const enabled=kanbanCredentialIntakePanel({...base,kanbanManualVaultEnabled:true,kanbanVaultItems:[]});
  expect(enabled.match(/data-kanban-secret/g)).toHaveLength(2);
  expect(enabled).not.toMatch(/name="(?:token|secret|value)"/i);
  expect(enabled).toContain("Guardar no OpenBao");
 });
 it("não permite reenviar um PAT que já consta como armazenado",()=>{
  const html=kanbanCredentialIntakePanel({...base,kanbanManualVaultEnabled:true,kanbanVaultItems:[
   {id:"a".repeat(32),credentialId:"github-pat-positive",label:"PAT positivo",state:"stored"}
  ]});
  expect(html).toContain("Armazenada no OpenBao");
  expect(html).not.toContain('data-credential-id="github-pat-positive"');
  expect(html).toContain('data-credential-id="github-pat-negative"');
 });
 it("recusa identificador inesperado antes de encaminhar ou reter o segredo",async()=>{
  let submit:((event:{preventDefault:()=>void})=>void|Promise<void>)|undefined;
  const button={disabled:false};
  const secret={value:"synthetic-invalid-token"};
  const expiry={value:""};
  const output={textContent:""};
  const form={
   dataset:{credentialId:"github-pat-production"},
   addEventListener:(_type:string,listener:EventListenerOrEventListenerObject)=>{
    submit=listener as (event:{preventDefault:()=>void})=>void|Promise<void>;
   },
   querySelector:(selector:string)=>{
    if(selector.includes("button"))return button;
    if(selector.includes("secret"))return secret;
    if(selector.includes("expiry"))return expiry;
    return output;
   },
   reset:()=>{}
  } as unknown as HTMLFormElement;
  let calls=0;
  const store=async (_id:"github-pat-positive"|"github-pat-negative",_value:string,_expiresAt:string)=>{calls++;};
  mountKanbanCredentialIntake(form,store);
  await submit?.({preventDefault(){}});
  expect(calls).toBe(0);
  expect(secret.value).toBe("");
  expect(output.textContent).toBe("Identificador de credencial inválido.");
 });

});
