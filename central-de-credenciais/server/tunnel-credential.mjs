import {chmod,copyFile,chown,lstat,rm} from "node:fs/promises";
import {constants} from "node:fs";
import {fileURLToPath} from "node:url";
const MAX=4096,SOURCE_MODES=new Set([0o600,0o400]),modeText=n=>n.toString(8).padStart(4,"0");
const template=()=>({source:{presence:"not_checked",type:"not_checked",owner:"not_checked",mode:"not_checked",permissions:"not_checked",size:"not_checked"},copy:"not_attempted",destination:{status:"not_checked",type:"not_checked",owner:"not_checked",mode:"not_checked",permissions:"not_checked",size:"not_checked"}});
export async function prepareTunnelCredential({sourceFile,destinationFile,sourceUid=0,serviceUid,serviceGid}={}){
 const diagnostics=template(),done=state=>({state,diagnostics});
 if(!sourceFile||!destinationFile||!Number.isInteger(serviceUid)||!Number.isInteger(serviceGid))return done("configuration_invalid");
 try{const old=await lstat(destinationFile);if(old.isDirectory()&&!old.isSymbolicLink()){diagnostics.destination.status="not_regular";diagnostics.destination.type="directory";return done("destination_not_regular");}await rm(destinationFile);diagnostics.destination.status="previous_copy_removed";}
 catch(e){if(e?.code==="ENOENT")diagnostics.destination.status="clear";else{diagnostics.destination.status="clear_failed";diagnostics.errorCode=e?.code||"UNKNOWN";return done("destination_clear_failed");}}
 let source;try{source=await lstat(sourceFile);}catch(e){if(e?.code==="ENOENT"){diagnostics.source.presence="missing";return done("missing");}diagnostics.source.presence="unreadable";diagnostics.errorCode=e?.code||"UNKNOWN";return done("source_read_failed");}
 diagnostics.source.presence="present";
 if(source.isSymbolicLink()){diagnostics.source.type="symlink";return done("source_symlink");}
 if(!source.isFile()){diagnostics.source.type="not_regular";return done("source_not_regular");}
 const sm=source.mode&0o7777;diagnostics.source.type="regular";diagnostics.source.owner=source.uid===0?"root":"other";diagnostics.source.mode=modeText(sm);diagnostics.source.permissions=SOURCE_MODES.has(sm)?"valid":"invalid";diagnostics.source.size=source.size>=1&&source.size<=MAX?"valid":"invalid";
 if(source.uid!==sourceUid)return done("source_owner_invalid");
 if(!SOURCE_MODES.has(sm))return done("source_permissions_invalid");
 if(source.size<1||source.size>MAX)return done("source_size_invalid");
 try{await copyFile(sourceFile,destinationFile,constants.COPYFILE_EXCL);diagnostics.copy="complete";}catch(e){diagnostics.copy="failed";diagnostics.errorCode=e?.code||"UNKNOWN";try{await rm(destinationFile);}catch{}return done("copy_failed");}
 try{await chown(destinationFile,serviceUid,serviceGid);}catch(e){diagnostics.destination.owner="not_set";diagnostics.errorCode=e?.code||"UNKNOWN";try{await rm(destinationFile);}catch{}return done("destination_owner_failed");}
 try{await chmod(destinationFile,0o600);}catch(e){diagnostics.destination.permissions="not_set";diagnostics.errorCode=e?.code||"UNKNOWN";try{await rm(destinationFile);}catch{}return done("destination_permissions_failed");}
 let dest;try{dest=await lstat(destinationFile);}catch(e){diagnostics.destination.status="unreadable";diagnostics.errorCode=e?.code||"UNKNOWN";return done(e?.code==="ENOENT"?"destination_missing":"destination_read_failed");}
 diagnostics.destination.status="present";
 if(dest.isSymbolicLink()){diagnostics.destination.type="symlink";try{await rm(destinationFile);}catch{}return done("destination_symlink");}
 if(!dest.isFile()){diagnostics.destination.type="not_regular";return done("destination_not_regular");}
 const dm=dest.mode&0o7777;diagnostics.destination.type="regular";diagnostics.destination.owner=dest.uid===serviceUid?"central":"other";diagnostics.destination.mode=modeText(dm);diagnostics.destination.permissions=dm===0o600?"valid":"invalid";diagnostics.destination.size=dest.size===source.size&&dest.size>=1&&dest.size<=MAX?"valid":"invalid";
 if(dest.uid!==serviceUid){try{await rm(destinationFile);}catch{}return done("destination_owner_invalid");}
 if(dm!==0o600){try{await rm(destinationFile);}catch{}return done("destination_permissions_invalid");}
 if(dest.size!==source.size||dest.size<1||dest.size>MAX){try{await rm(destinationFile);}catch{}return done("destination_size_invalid");}
 return done("ready");
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
 const result=await prepareTunnelCredential({sourceFile:"/config/tunnel-api-key",destinationFile:"/data/central/tunnel-api-key",sourceUid:0,serviceUid:Number(process.env.CENTRAL_MCP_TUNNEL_SERVICE_UID),serviceGid:Number(process.env.CENTRAL_MCP_TUNNEL_SERVICE_GID)});
 console.error("[central-credentials] "+JSON.stringify({stage:"mcp_tunnel_credential",code:result.state,...result.diagnostics}));
 process.stdout.write(result.state);
}
