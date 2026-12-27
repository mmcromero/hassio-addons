// One-shot runtime for Direct Credential Consumer. No listener. Public operator config only.
import {readFileSync,lstatSync,fstatSync,openSync,closeSync,writeFileSync,fsyncSync,linkSync,unlinkSync,constants} from "node:fs";
import {fetchAndSeal} from "./shared-transfer.mjs";
import {validateChain} from "./shared-transfer-contract.mjs";
const fail=()=>{throw Error("SHARED_TRANSFER_REJECTED")};
const privateRead=(path,max)=>{
 const fd=openSync(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{const s=fstatSync(fd);if(!s.isFile()||s.uid!==process.getuid()||s.nlink!==1||(s.mode&0o077)||s.size<1||s.size>max)fail();return readFileSync(fd)}
 finally{closeSync(fd)}
};
const dir="/data/shared-transfer", output="/config/shared-transfer";
async function main(){
 const s=lstatSync(dir),out=lstatSync(output);
 if(!s.isDirectory()||s.uid!==process.getuid()||(s.mode&0o077)||!out.isDirectory()||out.uid!==process.getuid()||(out.mode&0o077))fail();
 const raw=privateRead(dir+"/transfer.json",32768),cfg=JSON.parse(raw.toString("utf8"));
 try{lstatSync(output+"/envelope.json");console.log("SHARED_TRANSFER=ALREADY_EXPORTED");return}catch(e){if(e.code!=="ENOENT")throw e}
 const ca=privateRead(dir+"/server-ca.pem",16384),leaf=privateRead(dir+"/server.pem",16384);
 const {serverCAPin,...requestConfig}=cfg;
 validateChain(leaf,ca,cfg.serverPin,serverCAPin,cfg.origin);
 const receipt=await fetchAndSeal(requestConfig,{cert:privateRead(dir+"/client.pem",16384),key:privateRead(dir+"/client-key.pem",16384),ca});
 const staging=output+"/.envelope-"+receipt.meta.nonce+".tmp";
 const fd=openSync(staging,constants.O_CREAT|constants.O_EXCL|constants.O_WRONLY|constants.O_NOFOLLOW,0o600);
 try{try{writeFileSync(fd,JSON.stringify(receipt));fsyncSync(fd)}finally{closeSync(fd)}linkSync(staging,output+"/envelope.json")}finally{unlinkSync(staging)}
 const df=openSync(output,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);try{fsyncSync(df)}finally{closeSync(df)}
 console.log("SHARED_TRANSFER=ENVELOPE_READY");
}
main().catch(()=>{console.error("SHARED_TRANSFER=BLOCKED");process.exitCode=1});
