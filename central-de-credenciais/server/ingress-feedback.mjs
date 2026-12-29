import {accessNoticeCss,accessNoticeMarkup} from "./access-notice.mjs";
const pages=new Set(["/","/index.html","/embedded","/embedded/","/embedded/index.html"]);

function isDocumentRequest(req,pathname){
 if(!pages.has(pathname)||!["GET","HEAD"].includes(req.method))return false;
 const dest=req.headers["sec-fetch-dest"];
 if(dest)return dest==="document"||dest==="iframe"||dest==="frame";
 const accept=req.headers.accept;
 return typeof accept==="string"&&/(?:^|,)\s*text\/html\s*(?:;|,|$)/i.test(accept);
}

// A missing or foreign origin says nothing about the user's transport.
// This classification only decides the wording of an already denied request.
function isKnownHttpOrigin(headers){
 const origins=headers.origin??[], hosts=headers.host??[];
 return origins.length===1&&hosts.length===1&&Boolean(hosts[0])&&origins[0]===`http://${hosts[0]}`;
}

export function deniedIngressDocument(req,pathname,httpsUrl=""){
 if(!isDocumentRequest(req,pathname))return null;
 const httpOrigin=isKnownHttpOrigin(req.headersDistinct);
 return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Central de Credenciais</title><style>${accessNoticeCss}</style></head><body><main>${accessNoticeMarkup(httpOrigin?"http":"denied","h1",httpsUrl)}</main></body></html>`;
}
