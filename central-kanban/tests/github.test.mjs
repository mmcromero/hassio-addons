import {describe,expect,it,vi} from "vitest";
import {createGitHubClient} from "../server/github.mjs";
const response=(data,status=200,link="")=>({ok:status>=200&&status<300,status,json:async()=>data,headers:{get:name=>name.toLowerCase()==="link"?link:null}});
describe("GitHub auto-discovery read-only client",()=>{
 it("não consulta sem token",async()=>{const fetchImpl=vi.fn();const client=createGitHubClient({token:"",fetchImpl});await expect(client.getPortfolio()).rejects.toMatchObject({code:"GITHUB_NOT_CONFIGURED",status:503});expect(fetchImpl).not.toHaveBeenCalled();});
 it("inclui somente repositórios com marcador e agrupa por project.id",async()=>{
  const manifests={
   "mmcromero/app-a":{schema_version:1,project:{id:"produto-x",name:"Produto X",domain:"Produto",description:"Projeto de teste"}},
   "mmcromero/app-b":{schema_version:1,project:{id:"produto-x",name:"Produto X",domain:"Produto",description:"Projeto de teste",repositories:[{full_name:"mmcromero/app-b",role:"Distribuição"}]}},
   "mmcromero/off":{schema_version:1,project:{enabled:false,id:"off",name:"Off",domain:"Lab",description:"Desativado"}}
  };
  const fetchImpl=vi.fn(async(input,init)=>{const u=new URL(String(input));expect(init.method).toBe("GET");
   if(u.pathname==="/user/repos")return response(["app-a","app-b","off","sem-marker"].map(n=>({full_name:"mmcromero/"+n,owner:{login:"mmcromero"},default_branch:"main"})).concat([{full_name:"other/repo",owner:{login:"other"},default_branch:"main"}]));
   const m=u.pathname.match(/^\/repos\/(mmcromero\/[^/]+)\/contents\/.portal-governanca\.json$/);
   if(m){const value=manifests[m[1]];return value?response({type:"file",content:Buffer.from(JSON.stringify(value)).toString("base64")}):response({message:"Not Found"},404);}
   const name=u.pathname.match(/^\/repos\/(mmcromero\/[^/]+)$/)?.[1];
   if(name)return response({full_name:name,html_url:"https://github.com/"+name,private:true,default_branch:"main"});
   if(u.pathname.endsWith("/branches"))return response([{name:"main",commit:{sha:"abc"}}]);
   if(u.pathname.endsWith("/issues"))return u.searchParams.get("state")==="all"?response([{number:42,title:"Issue mais recente",state:"open",html_url:"https://github.com/mmcromero/app-a/issues/42",created_at:"2026-11-26T10:00:00Z",updated_at:"2026-11-27T10:00:00Z"}]):response([]);
   if(u.pathname.endsWith("/pulls")||u.pathname.endsWith("/releases")||u.pathname.endsWith("/commits"))return response([]);
   if(u.pathname.endsWith("/actions/runs"))return response({workflow_runs:[]});
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getPortfolio();
  expect(result.projects).toHaveLength(1);expect(result.projects[0].id).toBe("produto-x");
  expect(result.projects[0].repositories.map(r=>r.fullName)).toEqual(["mmcromero/app-a","mmcromero/app-b"]);
  expect(result.projects[0].repositories[1].role).toBe("Distribuição");
  expect(result.projects[0].repositories[0].snapshot.latestIssue).toMatchObject({number:42,title:"Issue mais recente",url:"https://github.com/mmcromero/app-a/issues/42"});
  expect(result.projects[0].repositories[0].snapshot.latestIssueState).toBe("available");
  expect(result.discovery.scannedRepositories).toBe(4);
 });
 it("consulta marcadores em paralelo respeitando o limite global de quatro requisições",async()=>{
  let active=0,maxActive=0;
  const repos=Array.from({length:8},(_,i)=>({full_name:"mmcromero/repo-"+i,owner:{login:"mmcromero"},default_branch:"main"}));
  const fetchImpl=vi.fn(async(input)=>{
   const u=new URL(String(input));
   if(u.pathname==="/user/repos")return response(repos);
   if(u.pathname.includes("/contents/.portal-governanca.json")){
    active++;maxActive=Math.max(maxActive,active);
    await new Promise(resolve=>setTimeout(resolve,5));
    active--;return response({message:"Not Found"},404);
   }
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getPortfolio();
  expect(result.projects).toEqual([]);
  expect(maxActive).toBeGreaterThan(1);
  expect(maxActive).toBeLessThanOrEqual(4);
 });
 it("retorna lista vazia quando nenhum repositório possui marcador",async()=>{
  const fetchImpl=vi.fn(async(input)=>{const u=new URL(String(input));if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/no-marker",owner:{login:"mmcromero"},default_branch:"main"}]);return response({message:"Not Found"},404);});
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getPortfolio();
  expect(result.projects).toEqual([]);expect(result.discovery.projectsFound).toBe(0);
 });
 it("rejeita JSON inválido sem incluir o repositório",async()=>{
  const fetchImpl=vi.fn(async(input)=>{const u=new URL(String(input));if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/bad",owner:{login:"mmcromero"},default_branch:"main"}]);return response({type:"file",content:Buffer.from("{bad").toString("base64")});});
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getPortfolio();
  expect(result.projects).toEqual([]);expect(result.discovery.warnings[0].code).toBe("GITHUB_INVALID_PROJECT_MANIFEST");
 });
 it("reutiliza cache e força nova descoberta quando solicitado",async()=>{
  const fetchImpl=vi.fn(async(input)=>{const u=new URL(String(input));if(u.pathname==="/user/repos")return response([]);return response([]);});
  const client=createGitHubClient({token:"test-token",fetchImpl});await client.getPortfolio();const n=fetchImpl.mock.calls.length;
  await client.getPortfolio();expect(fetchImpl.mock.calls.length).toBe(n);await client.getPortfolio([],{force:true});expect(fetchImpl.mock.calls.length).toBeGreaterThan(n);
 });
});

describe("cadastro controlado de marcadores",()=>{
 it("não permite escrita sem credencial separada",async()=>{
  const client=createGitHubClient({token:"read-token",fetchImpl:vi.fn()});
  await expect(client.registerProject({repositoryFullName:"mmcromero/demo",project:{id:"demo",name:"Demo",domain:"Produto",description:"Projeto demo"}})).rejects.toMatchObject({code:"GITHUB_WRITE_NOT_CONFIGURED",status:503});
 });
 it("cria marcador somente com token de escrita e na branch padrão",async()=>{
  const calls=[];
  const fetchImpl=vi.fn(async(input,init)=>{
   const u=new URL(String(input));calls.push({path:u.pathname,method:init.method,headers:init.headers,body:init.body});
   if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/demo",owner:{login:"mmcromero"},default_branch:"main",archived:false}]);
   if(u.pathname==="/repos/mmcromero/demo/contents/.portal-governanca.json"&&init.method==="GET")return response({message:"Not Found"},404);
   if(u.pathname==="/repos/mmcromero/demo/contents/.portal-governanca.json"&&init.method==="PUT")return response({content:{path:".portal-governanca.json"}});
   return response({message:"Not Found"},404);
  });
  const client=createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl});
  const result=await client.registerProject({repositoryFullName:"mmcromero/demo",project:{id:"demo",name:"Demo",domain:"Produto",description:"Projeto demo"}});
  const write=calls.find(c=>c.method==="PUT");
  expect(result).toMatchObject({success:true,repository:"mmcromero/demo",branch:"main",marker:".portal-governanca.json"});
  expect(write.headers.Authorization).toBe("Bearer write-token");
  const body=JSON.parse(write.body),manifest=JSON.parse(Buffer.from(body.content,"base64").toString("utf8"));
  expect(body.branch).toBe("main");expect(manifest.project.id).toBe("demo");
  expect(calls.filter(c=>c.method==="GET").every(c=>c.headers.Authorization==="Bearer read-token")).toBe(true);
 });
 it("cadastra rapidamente com metadados derivados do repositório GitHub",async()=>{
  const calls=[];
  const fetchImpl=vi.fn(async(input,init)=>{
   const u=new URL(String(input));calls.push({path:u.pathname,method:init.method,headers:init.headers,body:init.body});
   if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/meu-app",name:"Meu App",description:"Aplicação de demonstração",owner:{login:"mmcromero"},default_branch:"main",archived:false}]);
   if(u.pathname.endsWith("/contents/.portal-governanca.json")&&init.method==="GET")return response({message:"Not Found"},404);
   if(u.pathname.endsWith("/contents/.portal-governanca.json")&&init.method==="PUT")return response({content:{path:".portal-governanca.json"}});
   return response({message:"Not Found"},404);
  });
  const client=createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl});
  const result=await client.quickRegisterProject({repositoryFullName:"mmcromero/meu-app"});
  const write=calls.find(c=>c.method==="PUT"),manifest=JSON.parse(Buffer.from(JSON.parse(write.body).content,"base64").toString("utf8"));
  expect(result).toMatchObject({success:true,action:"created",repository:"mmcromero/meu-app",branch:"main",projectId:"meu-app",projectName:"Meu App"});
  expect(manifest.project).toMatchObject({id:"meu-app",name:"Meu App",domain:"Tecnologia",description:"Aplicação de demonstração",enabled:true});
  expect(manifest.project.repositories).toEqual([{full_name:"mmcromero/meu-app",role:"Repositório do projeto"}]);
  expect(write.headers.Authorization).toBe("Bearer write-token");
  expect(calls.filter(c=>c.method==="GET").every(c=>c.headers.Authorization==="Bearer read-token")).toBe(true);
 });
 it("reativa marcador desativado preservando metadados e SHA",async()=>{
  const existing={schema_version:1,project:{id:"meu-app",name:"Meu App",domain:"Produto",description:"Descrição original",enabled:false,repositories:[{full_name:"mmcromero/meu-app",role:"Código-fonte"}]}};
  const fetchImpl=vi.fn(async(input,init)=>{
   const u=new URL(String(input));
   if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/meu-app",owner:{login:"mmcromero"},default_branch:"main",archived:false}]);
   if(u.pathname.endsWith("/contents/.portal-governanca.json")&&init.method==="GET")return response({type:"file",sha:"blob-sha",content:Buffer.from(JSON.stringify(existing)).toString("base64")});
   if(u.pathname.endsWith("/contents/.portal-governanca.json")&&init.method==="PUT")return response({content:{path:".portal-governanca.json"}});
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl}).quickRegisterProject({repositoryFullName:"mmcromero/meu-app"});
  const write=fetchImpl.mock.calls.find(([,init])=>init.method==="PUT"),body=JSON.parse(write[1].body),manifest=JSON.parse(Buffer.from(body.content,"base64").toString("utf8"));
  expect(result.action).toBe("reactivated");expect(body.sha).toBe("blob-sha");
  expect(manifest.project).toMatchObject({id:"meu-app",name:"Meu App",domain:"Produto",description:"Descrição original",enabled:true});
  expect(manifest.project.repositories[0].role).toBe("Código-fonte");
 });
 it("descadastra alterando somente enabled e preserva o marcador por SHA",async()=>{
  const existing={schema_version:1,project:{id:"demo",name:"Demo",domain:"Produto",description:"Descrição preservada",repositories:[{full_name:"mmcromero/demo",role:"Código-fonte"}]}};
  const fetchImpl=vi.fn(async(input,init)=>{
   const u=new URL(String(input));
   if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/demo",owner:{login:"mmcromero"},default_branch:"main"}]);
   if(u.pathname.endsWith("/contents/.portal-governanca.json")&&init.method==="GET")return response({type:"file",sha:"marker-sha",content:Buffer.from(JSON.stringify(existing)).toString("base64")});
   if(u.pathname.endsWith("/contents/.portal-governanca.json")&&init.method==="PUT")return response({content:{path:".portal-governanca.json"}});
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl}).unregisterProject({repositoryFullName:"mmcromero/demo"});
  const write=fetchImpl.mock.calls.find(([,init])=>init.method==="PUT"),body=JSON.parse(write[1].body),manifest=JSON.parse(Buffer.from(body.content,"base64").toString("utf8"));
  expect(result).toMatchObject({success:true,action:"disabled",projectId:"demo"});
  expect(body.sha).toBe("marker-sha");
  expect(manifest.project).toMatchObject({id:"demo",name:"Demo",domain:"Produto",description:"Descrição preservada",enabled:false});
  expect(manifest.project.repositories).toEqual(existing.project.repositories);
 });
 it("não descadastra quando o marcador não existe",async()=>{
  const fetchImpl=vi.fn(async(input,init)=>{const u=new URL(String(input));if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/demo",owner:{login:"mmcromero"},default_branch:"main"}]);return response({message:"Not Found"},404);});
  await expect(createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl}).unregisterProject({repositoryFullName:"mmcromero/demo"})).rejects.toMatchObject({code:"GITHUB_MARKER_MISSING",status:409});
  expect(fetchImpl.mock.calls.some(([,init])=>init.method==="PUT")).toBe(false);
 });
 it("não permite cadastro rápido ou descadastro sem token de escrita separado",async()=>{
  const client=createGitHubClient({token:"read-token",fetchImpl:vi.fn()});
  await expect(client.quickRegisterProject({repositoryFullName:"mmcromero/demo"})).rejects.toMatchObject({code:"GITHUB_WRITE_NOT_CONFIGURED",status:503});
  await expect(client.unregisterProject({repositoryFullName:"mmcromero/demo"})).rejects.toMatchObject({code:"GITHUB_WRITE_NOT_CONFIGURED",status:503});
 });
 it("recusa sobrescrever marcador existente",async()=>{
  const fetchImpl=vi.fn(async(input,init)=>{const u=new URL(String(input));if(u.pathname==="/user/repos")return response([{full_name:"mmcromero/demo",owner:{login:"mmcromero"},default_branch:"main"}]);if(u.pathname.endsWith("/contents/.portal-governanca.json"))return response({type:"file",content:Buffer.from("{}").toString("base64")});return response([],200);});
  const client=createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl});
  await expect(client.registerProject({repositoryFullName:"mmcromero/demo",project:{id:"demo",name:"Demo",domain:"Produto",description:"Projeto demo"}})).rejects.toMatchObject({code:"GITHUB_MARKER_EXISTS",status:409});
  expect(fetchImpl.mock.calls.some(([,init])=>init.method==="PUT")).toBe(false);
 });
 it("rejeita repositório fora do owner autorizado",async()=>{
  const fetchImpl=vi.fn(async(input)=>{const u=new URL(String(input));if(u.pathname==="/user/repos")return response([]);return response({message:"Not Found"},404);});
  const client=createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl});
  await expect(client.registerProject({repositoryFullName:"other/demo",project:{id:"demo",name:"Demo",domain:"Produto",description:"Projeto demo"}})).rejects.toMatchObject({code:"GITHUB_INVALID_REGISTRATION",status:400});
 });
});

describe("GitHub issue-comment polling for Agent Protocol",()=>{
 it("retorna somente comentários marcados de Issues autorizadas",async()=>{
  const repo="mmcromero/portal-governanca";
  const marker={schema_version:1,project:{id:"portal-governanca",name:"Portal",domain:"platform",description:"Portal"}};
  const comment={id:77,body:"<!-- AGENT_PROTOCOL_EVENT --> payload",author_association:"OWNER",created_at:"2026-11-26T10:00:00Z",updated_at:"2026-11-26T10:00:00Z",issue_url:"https://api.github.com/repos/"+repo+"/issues/9",html_url:"https://github.com/"+repo+"/issues/9#issuecomment-77",user:{login:"mmcromero"}};
  const fetchImpl=vi.fn(async(input)=>{
   const u=new URL(String(input));
   if(u.pathname==="/user/repos")return response([{full_name:repo,owner:{login:"mmcromero"},default_branch:"main"}]);
   if(u.pathname==="/repos/"+repo+"/contents/.portal-governanca.json")return response({type:"file",content:Buffer.from(JSON.stringify(marker)).toString("base64")});
   if(u.pathname==="/repos/"+repo+"/issues/comments")return response([comment]);
   if(u.pathname==="/repos/"+repo+"/issues/9")return response({number:9,title:"Teste",html_url:"https://github.com/"+repo+"/issues/9"});
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"read-token",fetchImpl,now:()=>new Date("2026-11-26T10:05:00Z")}).getRecentAgentComments({since:"2026-11-26T09:55:00Z"});
  expect(result.eventCount).toBe(1);
  expect(result.events[0].headers["x-github-event"]).toBe("issue_comment");
  expect(result.events[0].body.comment.id).toBe(77);
  expect(result.events[0].body.issue.number).toBe(9);
 });
 it("ignora comentário editado e comentário de Pull Request",async()=>{
  const repo="mmcromero/portal-governanca";
  const marker={schema_version:1,project:{id:"portal-governanca",name:"Portal",domain:"platform",description:"Portal"}};
  const base={body:"<!-- AGENT_PROTOCOL_EVENT --> payload",author_association:"OWNER",created_at:"2026-11-26T10:00:00Z",issue_url:"https://api.github.com/repos/"+repo+"/issues/9",user:{login:"mmcromero"}};
  const fetchImpl=vi.fn(async(input)=>{
   const u=new URL(String(input));
   if(u.pathname==="/user/repos")return response([{full_name:repo,owner:{login:"mmcromero"},default_branch:"main"}]);
   if(u.pathname==="/repos/"+repo+"/contents/.portal-governanca.json")return response({type:"file",content:Buffer.from(JSON.stringify(marker)).toString("base64")});
   if(u.pathname==="/repos/"+repo+"/issues/comments")return response([{...base,id:1,updated_at:"2026-11-26T10:01:00Z"},{...base,id:2,updated_at:"2026-11-26T10:00:00Z",issue_url:"https://api.github.com/repos/"+repo+"/issues/10"}]);
   if(u.pathname==="/repos/"+repo+"/issues/10")return response({number:10,pull_request:{url:"https://api.github.com/repos/"+repo+"/pulls/10"}});
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"read-token",fetchImpl,now:()=>new Date("2026-11-26T10:05:00Z")}).getRecentAgentComments({since:"2026-11-26T09:55:00Z"});
  expect(result.eventCount).toBe(0);
 });
 it("rejeita janela de polling acima de 24 horas",async()=>{
  const fetchImpl=vi.fn();
  const client=createGitHubClient({token:"read-token",fetchImpl,now:()=>new Date("2026-11-26T10:05:00Z")});
  await expect(client.getRecentAgentComments({since:"2026-11-24T00:00:00Z"})).rejects.toMatchObject({code:"GITHUB_INVALID_AGENT_EVENT_WINDOW",status:400});
  expect(fetchImpl).not.toHaveBeenCalled();
 });
});


describe("consulta atual das Issues para iniciar conversa",()=>{
 it("consulta diretamente o GitHub, ignora Pull Requests e retorna a Issue mais recente por criação",async()=>{
  const issue={number:42,title:"Issue mais recente",state:"open",html_url:"https://github.com/mmcromero/demo/issues/42",created_at:"2026-12-01T10:00:00Z",updated_at:"2026-12-01T10:05:00Z"};
  const fetchImpl=vi.fn(async input=>{const url=new URL(String(input));
   expect(url.pathname).toBe("/repos/mmcromero/demo/issues");
   expect(url.searchParams.get("state")).toBe("all");
   expect(url.searchParams.get("sort")).toBe("created");
   expect(url.searchParams.get("direction")).toBe("desc");
   expect(url.searchParams.get("per_page")).toBe("100");
   return response([{number:99,pull_request:{url:"https://api.github.com/repos/mmcromero/demo/pulls/99"}},issue]);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getLatestIssues([{fullName:"mmcromero/demo"}]);
  expect(result).toEqual([{fullName:"mmcromero/demo",latestIssue:{number:42,title:"Issue mais recente",state:"open",url:issue.html_url,createdAt:issue.created_at,updatedAt:issue.updated_at},latestIssueState:"available"}]);
  expect(fetchImpl).toHaveBeenCalledTimes(1);
 });
 it("continua a paginação quando os 100 itens mais recentes são Pull Requests",async()=>{
  const issue={number:5,title:"Issue após PRs",state:"closed",html_url:"https://github.com/mmcromero/demo/issues/5",created_at:"2026-11-01T10:00:00Z",updated_at:"2026-11-02T10:00:00Z"};
  const pageOne=Array.from({length:100},(_,index)=>({number:1000-index,pull_request:{url:"https://api.github.com/repos/mmcromero/demo/pulls/"+(1000-index)}}));
  const fetchImpl=vi.fn(async input=>{const url=new URL(String(input));
   if(url.searchParams.get("page")==="1")return response(pageOne,200,'<https://api.github.com/repos/mmcromero/demo/issues?page=2>; rel="next"');
   return response([issue]);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getLatestIssues([{fullName:"mmcromero/demo"}]);
  expect(result[0].latestIssue.number).toBe(5);
  expect(fetchImpl).toHaveBeenCalledTimes(2);
 });
 it("declara ausência somente depois da última página confirmada",async()=>{
  const fetchImpl=vi.fn(async()=>response([{number:9,pull_request:{}}]));
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getLatestIssues([{fullName:"mmcromero/empty"}]);
  expect(result).toEqual([{fullName:"mmcromero/empty",latestIssue:null,latestIssueState:"empty"}]);
 });
 it("falha fechada quando qualquer repositório não pode ser consultado",async()=>{
  const fetchImpl=vi.fn(async()=>response({message:"Not Found"},404));
  await expect(createGitHubClient({token:"test-token",fetchImpl}).getLatestIssues([{fullName:"mmcromero/private"}])).rejects.toMatchObject({status:404});
 });
 it("não consulta sem token e valida as referências de repositório",async()=>{
  const fetchImpl=vi.fn();
  await expect(createGitHubClient({token:"",fetchImpl}).getLatestIssues([{fullName:"mmcromero/demo"}])).rejects.toMatchObject({code:"GITHUB_NOT_CONFIGURED"});
  await expect(createGitHubClient({token:"test-token",fetchImpl}).getLatestIssues([{fullName:"other/demo/extra"}])).rejects.toMatchObject({code:"GITHUB_INVALID_PROJECT_REPOSITORIES"});
  expect(fetchImpl).not.toHaveBeenCalled();
 });
});


describe("GitHub — consulta de todas as Issues abertas por projeto",()=>{
 it("inclui Issues antigas e novas abertas, resumo da descrição e exclui Pull Requests",async()=>{
  const issue={number:12,title:"Pendência antiga",state:"open",html_url:"https://github.com/mmcromero/demo/issues/12",created_at:"2026-11-01T10:00:00Z",updated_at:"2026-11-20T10:00:00Z",body:"Revisar **navegação** e [central de recursos](https://example.com).",labels:[{name:"governança"}]};
  const newer={number:13,title:"Nova tarefa",state:"open",html_url:"https://github.com/mmcromero/demo/issues/13",created_at:"2026-12-01T10:00:00Z",updated_at:"2026-12-01T10:05:00Z",body:"Implementar a próxima etapa.",labels:[]};
  const pull={number:99,pull_request:{url:"https://api.github.com/repos/mmcromero/demo/pulls/99"}};
  const fetchImpl=vi.fn(async input=>{
   const url=new URL(String(input));
   expect(url.pathname).toBe("/repos/mmcromero/demo/issues");
   expect(url.searchParams.get("state")).toBe("open");
   expect(url.searchParams.get("sort")).toBe("updated");
   expect(url.searchParams.get("direction")).toBe("desc");
   expect(url.searchParams.get("per_page")).toBe("100");
   return response([newer,pull,issue]);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getProjectOpenIssues([{fullName:"mmcromero/demo"}]);
  expect(result).toEqual([{
   fullName:"mmcromero/demo",totalOpenIssues:2,truncated:false,state:"available",
   issues:[
    {number:13,title:"Nova tarefa",state:"open",url:newer.html_url,createdAt:newer.created_at,updatedAt:newer.updated_at,labels:[],summary:"Implementar a próxima etapa."},
    {number:12,title:"Pendência antiga",state:"open",url:issue.html_url,createdAt:issue.created_at,updatedAt:issue.updated_at,labels:["governança"],summary:"Revisar navegação e central de recursos."}
   ]
  }]);
  expect(fetchImpl).toHaveBeenCalledTimes(1);
 });
 it("continua a paginação até localizar Issues após uma página só com Pull Requests",async()=>{
  const pageOne=Array.from({length:100},(_,index)=>({number:1000-index,pull_request:{url:"https://api.github.com/repos/mmcromero/demo/pulls/"+(1000-index)}}));
  const oldIssue={number:5,title:"Issue aberta após PRs",state:"open",html_url:"https://github.com/mmcromero/demo/issues/5",created_at:"2026-11-01T10:00:00Z",updated_at:"2026-11-02T10:00:00Z",body:"Descrição."};
  const fetchImpl=vi.fn(async input=>{
   const url=new URL(String(input));
   if(url.searchParams.get("page")==="1")return response(pageOne,200,'<https://api.github.com/repos/mmcromero/demo/issues?page=2>; rel="next"');
   return response([oldIssue]);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getProjectOpenIssues([{fullName:"mmcromero/demo"}]);
  expect(result[0].issues[0].number).toBe(5);
  expect(fetchImpl).toHaveBeenCalledTimes(2);
 });
 it("conta todas as Issues abertas e marca a lista limitada",async()=>{
  const issues=Array.from({length:100},(_,index)=>({
   number:100-index,title:"Issue "+index,state:"open",
   html_url:"https://github.com/mmcromero/demo/issues/"+(100-index),
   created_at:"2026-11-01T10:00:00Z",updated_at:"2026-12-01T10:00:00Z",
   body:"Descrição "+index
  }));
  const result=await createGitHubClient({token:"test-token",fetchImpl:vi.fn(async()=>response(issues))})
   .getProjectOpenIssues([{fullName:"mmcromero/demo"}]);
  expect(result[0].totalOpenIssues).toBe(100);
  expect(result[0].issues).toHaveLength(30);
  expect(result[0].truncated).toBe(true);
 });
 it("declara zero pendências somente após a consulta completa",async()=>{
  const result=await createGitHubClient({token:"test-token",fetchImpl:vi.fn(async()=>response([]))})
   .getProjectOpenIssues([{fullName:"mmcromero/empty"}]);
  expect(result[0]).toEqual({fullName:"mmcromero/empty",totalOpenIssues:0,issues:[],truncated:false,state:"empty"});
 });
 it("falha fechada quando a consulta de um repositório falha ou a referência é inválida",async()=>{
  const fetchImpl=vi.fn(async()=>response({message:"Not Found"},404));
  await expect(createGitHubClient({token:"test-token",fetchImpl}).getProjectOpenIssues([{fullName:"mmcromero/private"}]))
   .rejects.toMatchObject({status:404});
  await expect(createGitHubClient({token:"test-token",fetchImpl}).getProjectOpenIssues([{fullName:"other/demo/extra"}]))
   .rejects.toMatchObject({code:"GITHUB_INVALID_PROJECT_REPOSITORIES"});
 });
});

describe("GitHub — resiliência de leitura e contexto completo",()=>{
 const repo=fullName=>({fullName});
 const issue=(number,fullName="mmcromero/demo")=>({number,title:"Issue "+number,state:"open",html_url:"https://github.com/"+fullName+"/issues/"+number,created_at:"2026-11-01T10:00:00Z",updated_at:"2026-12-01T10:00:00Z",body:"Descrição",labels:[]});
 const reply=(data,status=200,headers={})=>({status,ok:status>=200&&status<300,json:async()=>data,headers:{get:name=>headers[name.toLowerCase()]??null}});
 function lab(fetchImpl){let ms=Date.parse("2026-12-03T23:00:00Z");const sleeps=[];const client=createGitHubClient({token:"test-token",fetchImpl,clock:()=>ms,now:()=>new Date(ms),sleep:async delay=>{sleeps.push(delay);ms+=delay;},logImpl:()=>{}});return{client,sleeps,advance:n=>{ms+=n;}};}
 it("distingue 401 e 403 de permissão sem retry",async()=>{
  for(const [status,body,code] of [[401,"Bad credentials","GITHUB_HTTP_401"],[403,"Resource not accessible by personal access token","GITHUB_PERMISSION_DENIED"],[403,"Forbidden","GITHUB_HTTP_403"]]){
   const f=vi.fn(async()=>reply({message:body},status));const {client,sleeps}=lab(f);
   await expect(client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({status,code});
   expect(f).toHaveBeenCalledTimes(1);expect(sleeps).toEqual([]);
  }
 });
 it("respeita Retry-After curto e recupera 429 automaticamente",async()=>{
  const f=vi.fn().mockResolvedValueOnce(reply({message:"secondary rate limit"},429,{"retry-after":"2"})).mockResolvedValueOnce(reply([issue(1)]));
  const {client,sleeps}=lab(f);const rows=await client.getProjectOpenIssues([repo("mmcromero/demo")]);
  expect(rows[0].totalOpenIssues).toBe(1);expect(sleeps).toEqual([2000]);expect(f).toHaveBeenCalledTimes(2);
 });
 it("bloqueia novas leituras até reset principal, sem reutilizar resposta velha",async()=>{
  const reset=String(Date.parse("2026-12-03T23:01:00Z")/1000);
  const f=vi.fn().mockResolvedValueOnce(reply({message:"API rate limit exceeded"},403,{"x-ratelimit-remaining":"0","x-ratelimit-reset":reset})).mockResolvedValueOnce(reply([]));
  const {client,advance}=lab(f);
  await expect(client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({status:429,code:"GITHUB_RATE_LIMIT_PRIMARY",retryAfterSeconds:61});
  await expect(client.getProjectOpenIssues([repo("mmcromero/other")])).rejects.toMatchObject({code:"GITHUB_RATE_LIMIT_PRIMARY"});
  expect(f).toHaveBeenCalledTimes(1);advance(61000);
  expect((await client.getProjectOpenIssues([repo("mmcromero/demo")]))[0].state).toBe("empty");expect(f).toHaveBeenCalledTimes(2);
 });
 it("403 secundário sem headers espera no mínimo 60 s e não repete",async()=>{
  const f=vi.fn(async()=>reply({message:"You have exceeded a secondary rate limit"},403));const {client}=lab(f);
  await expect(client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({status:429,code:"GITHUB_RATE_LIMIT_SECONDARY",retryAfterSeconds:60});
  expect(f).toHaveBeenCalledTimes(1);
 });
 it("recupera rede e 503 com tentativas limitadas",async()=>{
  const f=vi.fn().mockRejectedValueOnce(new Error("network")).mockResolvedValueOnce(reply({},503)).mockResolvedValueOnce(reply([issue(1)]));
  const {client,sleeps}=lab(f);expect((await client.getProjectOpenIssues([repo("mmcromero/demo")]))[0].totalOpenIssues).toBe(1);
  expect(sleeps).toEqual([250,500]);expect(f).toHaveBeenCalledTimes(3);
 });
 it("revalida ETag de lista única e compartilha apenas consultas simultâneas",async()=>{
  const f=vi.fn().mockResolvedValueOnce(reply([issue(2),issue(1)],200,{etag:'"a"'})).mockResolvedValueOnce(reply(null,304));
  const {client}=lab(f);const refs=[repo("mmcromero/demo")];const [a,b]=await Promise.all([client.getProjectOpenIssues(refs),client.getProjectOpenIssues(refs)]);
  expect(a).toEqual(b);expect(a[0].totalOpenIssues).toBe(2);expect(f).toHaveBeenCalledTimes(1);
  expect(await client.getProjectOpenIssues(refs)).toEqual(a);expect(f).toHaveBeenCalledTimes(2);
  expect(f.mock.calls[1][1].headers["If-None-Match"]).toBe('"a"');
 });
 it("reconsulta todas as páginas sem cache condicional quando há paginação",async()=>{
  const first=reply([issue(2)],200,{etag:'"a"',link:'<https://api.github.com/repos/mmcromero/demo/issues?page=2>; rel="next"'});
  const f=vi.fn().mockResolvedValueOnce(first).mockResolvedValueOnce(reply([issue(1)],200,{etag:'"b"'})).mockResolvedValueOnce(first).mockResolvedValueOnce(reply([issue(1),issue(3)],200,{etag:'"c"'}));
  const {client}=lab(f);const refs=[repo("mmcromero/demo")];
  expect((await client.getProjectOpenIssues(refs))[0].totalOpenIssues).toBe(2);
  expect((await client.getProjectOpenIssues(refs))[0].totalOpenIssues).toBe(3);
  expect(f.mock.calls.every(([,init])=>!init.headers["If-None-Match"])).toBe(true);
 });
 it("recusa registros ausentes, links de outro repositório ou datas inválidas",async()=>{
  for(const invalid of [null,{...issue(1),html_url:"https://example.com/issues/1"},{...issue(1),updated_at:"bad"}]){
   const {client}=lab(vi.fn(async()=>reply([invalid])));
   await expect(client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({code:"GITHUB_INCOMPLETE_OPEN_ISSUE"});
  }
 });
 it("não retorna contexto parcial nem cache em caso de falha de outro repositório",async()=>{
  const f=vi.fn(async(input)=>String(input).includes("/other/")?reply({message:"Forbidden"},403):reply([issue(1)],200,{etag:'"a"'}));
  const {client}=lab(f);await client.getProjectOpenIssues([repo("mmcromero/demo")]);
  await expect(client.getProjectOpenIssues([repo("mmcromero/demo"),repo("mmcromero/other")])).rejects.toMatchObject({status:403});
 });
 it("mantém contagem independente de múltiplos repositórios e recusa duplicação entre páginas",async()=>{
  const f=vi.fn(async(input)=>reply([issue(1,String(input).includes("/other/")?"mmcromero/other":"mmcromero/demo")]));
  const {client}=lab(f);const rows=await client.getProjectOpenIssues([repo("mmcromero/demo"),repo("mmcromero/other")]);expect(rows.map(r=>r.totalOpenIssues)).toEqual([1,1]);
  const dupe=lab(vi.fn(async()=>reply([issue(1)],200,{link:'<https://api.github.com/repos/mmcromero/demo/issues?page=2>; rel="next"'})));
  await expect(dupe.client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({code:"GITHUB_OPEN_ISSUE_PAGE_CHANGED"});
 });
 it("falha em 304 sem cache e não reutiliza cache em 401",async()=>{
  const missing=lab(vi.fn(async()=>reply(null,304)));
  await expect(missing.client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({code:"GITHUB_INVALID_NOT_MODIFIED"});
  const f=vi.fn().mockResolvedValueOnce(reply([issue(1)],200,{etag:'"a"'})).mockResolvedValueOnce(reply({},401));
  const {client}=lab(f);await client.getProjectOpenIssues([repo("mmcromero/demo")]);
  await expect(client.getProjectOpenIssues([repo("mmcromero/demo")])).rejects.toMatchObject({status:401});
 });
});

describe("resolução de projeto explicitamente autorizado",()=>{
 it("consulta somente o repositório permitido e seu marcador",async()=>{
  const manifest={schema_version:1,project:{id:"demo",name:"Demo",domain:"Produto",description:"Projeto demo"}};
  const fetchImpl=vi.fn(async input=>{
   const u=new URL(String(input));
   if(u.pathname==="/repos/mmcromero/demo")return response({full_name:"mmcromero/demo",owner:{login:"mmcromero"},node_id:"REPO_NODE",default_branch:"main",private:true,archived:false});
   if(u.pathname==="/repos/mmcromero/demo/contents/.portal-governanca.json")return response({type:"file",content:Buffer.from(JSON.stringify(manifest)).toString("base64")});
   return response({message:"Not Found"},404);
  });
  const result=await createGitHubClient({token:"test-token",fetchImpl}).getAuthorizedProjects([{projectId:"demo",repository:"mmcromero/demo"}]);
  expect(result.projects).toEqual([{id:"demo",name:"Demo",domain:"Produto",summary:"Projeto demo",repositories:[{fullName:"mmcromero/demo",nodeId:"REPO_NODE",role:"Repositório do projeto"}]}]);
  expect(result.scannedRepositories).toBe(1);
  expect(fetchImpl.mock.calls.map(([input])=>new URL(String(input)).pathname)).toEqual([
   "/repos/mmcromero/demo","/repos/mmcromero/demo/contents/.portal-governanca.json"
  ]);
  expect(fetchImpl.mock.calls.some(([input])=>new URL(String(input)).pathname==="/user/repos")).toBe(false);
 });
 it("bloqueia um marcador que não corresponde ao projectId permitido",async()=>{
  const manifest={schema_version:1,project:{id:"other",name:"Other",domain:"Produto",description:"Outro projeto"}};
  const fetchImpl=vi.fn(async input=>{
   const u=new URL(String(input));
   if(u.pathname==="/repos/mmcromero/demo")return response({full_name:"mmcromero/demo",owner:{login:"mmcromero"},node_id:"REPO_NODE",default_branch:"main",private:true,archived:false});
   if(u.pathname==="/repos/mmcromero/demo/contents/.portal-governanca.json")return response({type:"file",content:Buffer.from(JSON.stringify(manifest)).toString("base64")});
   return response({message:"Not Found"},404);
  });
  await expect(createGitHubClient({token:"test-token",fetchImpl}).getAuthorizedProjects([{projectId:"demo",repository:"mmcromero/demo"}]))
   .rejects.toMatchObject({code:"GITHUB_AGENT_TARGET_MISMATCH",status:409});
 });
});
