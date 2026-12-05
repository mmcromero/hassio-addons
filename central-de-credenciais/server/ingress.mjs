const INGRESS_PREFIX="/api/hassio_ingress/";

export function normalizePeerAddress(value){
 if(typeof value!=="string")return "";
 let address=value.toLowerCase().split("%")[0];
 if(address.startsWith("::ffff:"))address=address.slice(7);
 return address;
}
export function isIngressPeer(value){return normalizePeerAddress(value)==="172.30.32.2";}
export function isLoopbackPeer(value){
 const address=normalizePeerAddress(value);
 return address==="127.0.0.1"||address==="::1";
}
export function getIngressBasePath(value){
 if(typeof value!=="string")return null;
 const candidate=value.trim().replace(/\/+$/,"");
 if(!candidate.startsWith(INGRESS_PREFIX))return null;
 const token=candidate.slice(INGRESS_PREFIX.length);
 if(!token||token==="."||token===".."||token.includes("/")||token.includes("\\")||token.includes("?")||token.includes("#"))return null;
 if(!/^[A-Za-z0-9._~=-]{1,512}$/.test(token))return null;
 return candidate;
}
export function stripIngressPath(pathname,basePath){
 if(typeof pathname!=="string"||typeof basePath!=="string")return null;
 // Supervisor/proxy variants: some preserve the external Ingress prefix in
 // the upstream path; others strip it before forwarding. The caller MUST
 // validate both the trusted proxy peer and X-Ingress-Path before using this.
 if(pathname===basePath||pathname===basePath+"/")return "/";
 if(pathname.startsWith(basePath+"/"))return pathname.slice(basePath.length)||"/";
 // A different dynamic Ingress token is never an app-relative path.
 if(pathname.startsWith(INGRESS_PREFIX))return null;
 // The session header is the authority for the dynamic base path. When the
 // trusted proxy has already stripped that prefix, retain the app-relative path.
 if(pathname.startsWith("/")&&!pathname.startsWith("//"))return pathname;
 // Normalize the duplicated root slash defensively, without accepting other
 // doubled path segments or an unrelated Ingress prefix.
 if(pathname==="//")return "/";
 return null;
}

export function isN8nPeer(value,allowedPeer){
 const expected=normalizePeerAddress(allowedPeer);
 return Boolean(expected&&normalizePeerAddress(value)===expected);
}

// Dedicated MCP route is independent of browser Ingress; only loopback or explicit n8n peer.
export function isKanbanMcpPeer(value,{allowN8n=false,n8nPeer=""}={}){
 if(isLoopbackPeer(value))return true;
 const expected=normalizePeerAddress(n8nPeer);
 return allowN8n===true&&/^172\.30\.(?:32|33)\.(?:[0-9]{1,3})$/.test(expected)&&!isIngressPeer(expected)&&isN8nPeer(value,expected);
}
const POST_API_PATHS = new Set([
  "/api/v1/projects/register",
  "/api/v1/projects/quick-register",
  "/api/v1/projects/unregister",
  "/api/v1/records",
  "/api/v1/agent-events",
  "/api/v1/missions",
  "/api/v1/timeline/collect",
  "/api/v1/timeline/end",
  "/api/v1/timeline/cancel",
  "/api/v1/credentials",
  "/api/v1/credentials/store",
  "/api/v1/credentials/kanban-manual",
  "/api/v1/credentials/status",
  "/api/v1/credentials/admin",
  "/api/v1/credentials/external-profiles",
  "/api/v1/openbao/identity",
  "/api/v1/openbao/configure",
  "/api/v1/kanban/diagnostic",
  "/api/v1/kanban/ensure",
  "/api/v1/kanban/move",
  "/api/v1/kanban/cards",
  "/api/v1/kanban/reorder",
  "/api/v1/kanban/columns"
]);

export function isAllowedPostPath(pathname){
 return typeof pathname === "string" && POST_API_PATHS.has(pathname);
}
