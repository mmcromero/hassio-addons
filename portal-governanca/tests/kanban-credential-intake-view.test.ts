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
 it("permite recuperar perfil unconfirmed sem bloquear o formulário",()=>{
  const html=kanbanCredentialIntakePanel({...base,kanbanManualVaultEnabled:true,kanbanVaultItems:[
   {id:"a".repeat(32),credentialId:"github-pat-positive",label:"PAT positivo",state:"unconfirmed"}
  ]});
  expect(html).toContain("Preparação incompleta");
  expect(html).toContain("Perfil incompleto");
  expect(html.match(/data-kanban-credential-form/g)).toHaveLength(2);
  expect(html.match(/data-kanban-secret[^>]*disabled/g)).toHaveLength(0);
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


 it("preserva o recibo de sucesso e identifica quando a gravação foi recuperada",async()=>{
  let submit:((event:{preventDefault:()=>void})=>void|Promise<void>)|undefined;
  const button={disabled:false};
  const secret={value:"synthetic-pat"};
  const expiry={value:""};
  const output={textContent:""};
  const form={
   dataset:{credentialId:"github-pat-positive"},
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
  let storedId="";
  let recovered=false;
  const store=async()=>({state:"stored",version:1,recoveredAfterAmbiguousResponse:true});
  mountKanbanCredentialIntake(form,store,async(id,receipt)=>{
   storedId=id;
   recovered=(receipt as {recoveredAfterAmbiguousResponse?:boolean}).recoveredAfterAmbiguousResponse===true;
  });
  await submit?.({preventDefault(){}});
  expect(storedId).toBe("github-pat-positive");
  expect(recovered).toBe(true);
  expect(secret.value).toBe("");
  expect(output.textContent).toContain("OpenBao confirmou");
 });
 it("mostra código e etapa da falha e solicita releitura antes de novo envio",async()=>{
  let submit:((event:{preventDefault:()=>void})=>void|Promise<void>)|undefined;
  const button={disabled:false};
  const secret={value:"synthetic-pat"};
  const expiry={value:""};
  const output={textContent:""};
  const form={
   dataset:{credentialId:"github-pat-positive"},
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
  let failureId="";
  const store=async()=>{throw Object.assign(new Error("O OpenBao não confirmou a gravação."),{
   status:503,code:"KANBAN_CREDENTIAL_STORE_UNCONFIRMED",stage:"inventory_store"
  });};
  mountKanbanCredentialIntake(form,store,undefined,async id=>{failureId=id;});
  await submit?.({preventDefault(){}});
  expect(failureId).toBe("github-pat-positive");
  expect(secret.value).toBe("");
  expect(output.textContent).toContain("KANBAN_CREDENTIAL_STORE_UNCONFIRMED");
  expect(output.textContent).toContain("inventory_store");
  expect(output.textContent).toContain("Não reenvie");
 });
 it("não transforma falha da atualização visual em falha de armazenamento",async()=>{
  let submit:((event:{preventDefault:()=>void})=>void|Promise<void>)|undefined;
  const button={disabled:false};
  const secret={value:"synthetic-pat"};
  const expiry={value:""};
  const output={textContent:""};
  const form={
   dataset:{credentialId:"github-pat-positive"},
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
  mountKanbanCredentialIntake(form,async()=>({state:"stored",version:1}),async()=>{throw new Error("refresh failed");});
  await submit?.({preventDefault(){}});
  expect(output.textContent).toContain("OpenBao confirmou");
  expect(output.textContent).toContain("Atualizar catálogo");
  expect(output.textContent).not.toContain("Resultado não confirmado");
 });

});
