import type {PortfolioSnapshot,RepositoryActionResult,RepositoryCatalog,RepositoryCatalogItem} from "./api/client";
export function applyRepositoryActionToCatalog(catalog:RepositoryCatalog|null,result:RepositoryActionResult):RepositoryCatalog|null{
 if(!catalog)return catalog;
 const markerStatus:RepositoryCatalogItem["markerStatus"]=result.action==="disabled"||result.action==="already_disabled"?"disabled":"registered";
 let found=false;
 const repositories=catalog.repositories.map(repository=>{
  if(repository.fullName!==result.repository)return repository;
  found=true;
  return{...repository,markerStatus,projectId:result.projectId,projectName:result.projectName??repository.projectName,projectDomain:result.projectDomain??repository.projectDomain,projectSummary:result.projectSummary??repository.projectSummary,role:result.role??repository.role,error:undefined};
 });
 if(!found)return catalog;
 return{...catalog,updatedAt:new Date().toISOString(),repositories};
}

export function applyRepositoryCatalogToPortfolioSnapshot(snapshot:PortfolioSnapshot|null,catalog:RepositoryCatalog|null):PortfolioSnapshot|null{
 if(!snapshot||!catalog)return snapshot;
 const previous=new Map<string,PortfolioSnapshot["projects"][number]["repositories"][number]>();
 for(const project of snapshot.projects)for(const repository of project.repositories)previous.set(repository.fullName,repository);
 const projects=new Map<string,PortfolioSnapshot["projects"][number]>();
 const warnings=[...(catalog.warnings||[])];
 for(const item of catalog.repositories){
  if(item.markerStatus!=="registered")continue;
  if(!item.projectId||!item.projectName||!item.projectDomain||!item.projectSummary){
   warnings.push({repository:item.fullName,code:"GITHUB_PROJECT_METADATA_MISSING",message:"Metadados do marcador não estão completos."});
   continue;
  }
  let project=projects.get(item.projectId);
  if(!project){
   project={id:item.projectId,name:item.projectName,domain:item.projectDomain,summary:item.projectSummary,repositories:[]};
   projects.set(item.projectId,project);
  }else if(project.name!==item.projectName||project.domain!==item.projectDomain||project.summary!==item.projectSummary){
   warnings.push({repository:item.fullName,code:"GITHUB_PROJECT_METADATA_CONFLICT",message:"Metadados divergentes para project.id "+item.projectId+" em "+item.fullName});
   continue;
  }
  const old=previous.get(item.fullName);
  project.repositories.push({fullName:item.fullName,role:item.role||"Repositório do projeto",defaultBranch:item.defaultBranch,lifecycle:item.lifecycle===undefined?old?.lifecycle:item.lifecycle,snapshot:old?.snapshot||{fullName:item.fullName,status:"not_queried",errors:[]}});
 }
 const nextProjects=[...projects.values()].sort((a,b)=>a.name.localeCompare(b.name,"pt-BR"));
 return{...snapshot,discovery:{...snapshot.discovery,scannedRepositories:catalog.repositories.length,projectsFound:nextProjects.length,warnings},projects:nextProjects};
}
