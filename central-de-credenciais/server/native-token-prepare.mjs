// Root startup only: move a separate local bearer from protected addon_config
// to the service's private state. Do not print values or reuse the legacy key.
import fs from 'node:fs';
import path from 'node:path';
import {randomBytes} from 'node:crypto';
import {readNativeToken} from './metadata-mcp-native.mjs';
const source='/config/universal-mcp-token',dest='/data/central/native-mcp-token';
const uid=Number(process.env.CENTRAL_SERVICE_UID),gid=Number(process.env.CENTRAL_SERVICE_GID);
let tmp;
try{
 if(process.getuid()!==0||!Number.isSafeInteger(uid)||uid<=0||!Number.isSafeInteger(gid)||gid<=0)throw Error('identity');
 const parent=fs.lstatSync(path.dirname(dest));
 if(!parent.isDirectory()||parent.isSymbolicLink()||parent.uid!==uid||(parent.mode&0o077)!==0)throw Error('directory');
 const token=readNativeToken(source,0);
 try{
  const old=fs.lstatSync(dest);
  if(!old.isFile()||old.isSymbolicLink()||old.uid!==uid||old.nlink!==1||(old.mode&0o077)!==0)throw Error('destination');
 }catch(e){if(e.code!=='ENOENT')throw e;}
 tmp=path.join(path.dirname(dest),'.native-token-'+randomBytes(12).toString('hex'));
 const fd=fs.openSync(tmp,fs.constants.O_WRONLY|fs.constants.O_CREAT|fs.constants.O_EXCL|fs.constants.O_NOFOLLOW,0o600);
 try{fs.writeFileSync(fd,token+'\n');fs.fchownSync(fd,uid,gid);fs.fchmodSync(fd,0o600);fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
 fs.renameSync(tmp,dest);tmp=undefined;
 process.stdout.write('protected\n');
}catch{process.stdout.write('unavailable\n');}
finally{if(tmp)try{fs.unlinkSync(tmp);}catch{}}
