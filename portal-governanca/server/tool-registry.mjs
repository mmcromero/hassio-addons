import {getIngressBasePath} from "./ingress.mjs";

// Only declared tools can be resolved. Never store an Ingress URL or credential.
export const toolRegistry=Object.freeze([
 Object.freeze({id:"central-kanban",projectId:"fabrica-de-ideias-central-kanban",displayName:"Central Kanban",icon:"columns",integrationVersion:"1.0",transport:"ha-ingress",slug:"45c28620_central_kanban",entrypoint:"/embedded/",healthPath:"/embedded/health",capabilities:Object.freeze(["project-context","kanban"])}),
 Object.freeze({id:"central-de-midias",projectId:"gerenciador-de-midias",displayName:"Central de Mídias",icon:"images",integrationVersion:"1.0",transport:"ha-ingress",slug:"45c28620_umdoislab_media_bridge",entrypoint:"/embedded/",healthPath:"/embedded/health",capabilities:Object.freeze(["libraries","categories","classification","streaming","download","fullscreen"])})
]);
export function lookupTool(id){return toolRegistry.find(tool=>tool.id===id)||null;}
export function publicTool(tool){
 const {id,projectId,displayName,icon,integrationVersion,transport,capabilities}=tool;
 return {id,projectId,displayName,icon,integrationVersion,transport,capabilities,independentPath:"/"+tool.slug};
}
export function validateIngressBase(value){
 if(typeof value!=="string")return null;
 const base=getIngressBasePath(value);
 return base&&value===base+"/"?base+"/":null;
}
export function resolveToolTarget(tool,payload){
 if(!tool||lookupTool(tool.id)!==tool)return null;
 const app=payload?.data;
 if(!app||app.slug!==tool.slug||app.state!=="started"||app.ingress!==true)return null;
 const ingressBase=validateIngressBase(app.ingress_url);
 if(!ingressBase)return null;
 return {id:tool.id,ingressBase,version:typeof app.version==="string"?app.version:null};
}
export function validateResolvedTool(tool,payload){
 if(!tool||lookupTool(tool.id)!==tool||payload?.id!==tool.id)return null;
 const ingressBase=validateIngressBase(payload.ingressBase);
 return ingressBase?{...publicTool(tool),ingressBase,version:typeof payload.version==="string"?payload.version:null}:null;
}
