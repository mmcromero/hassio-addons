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

export function deniedIngressDocument(req,pathname){
 if(!isDocumentRequest(req,pathname))return null;
 const httpOrigin=isKnownHttpOrigin(req.headersDistinct);
 const title=httpOrigin?"Acesso seguro necessário":"Acesso não autorizado";
 const guidance=httpOrigin
  ?"Abra o Home Assistant pelo endereço HTTPS configurado (o externo, se necessário)."
  :"Abra o Home Assistant pelo endereço HTTPS configurado, entre com sua conta de administrador e tente abrir a Central novamente.";
 return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Central de Credenciais</title><style>body{margin:0;font:1rem/1.5 system-ui,sans-serif;color:CanvasText;background:Canvas;color-scheme:light dark}main{max-width:38rem;margin:0 auto;padding:clamp(1rem,5vw,3rem)}h1{line-height:1.2}</style></head><body><main><p>Central de Credenciais</p><h1>${title}</h1><p>${guidance}</p></main></body></html>`;
}
