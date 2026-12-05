import {readFile,open} from "node:fs/promises";
export async function initializeAssistedRequests(catalog,marker){
 try{await readFile(marker);return;}catch(error){if(error.code!=="ENOENT")throw error;}
 const records=JSON.parse(await readFile(new URL("./assisted-initial.json",import.meta.url),"utf8"));
 for(const record of records)await catalog.prepare(record,"assisted-migration");
 try{const file=await open(marker,"wx",0o600);try{await file.writeFile("completed\n");await file.sync();}finally{await file.close();}}catch(error){if(error.code!=="EEXIST")throw error;}
}
