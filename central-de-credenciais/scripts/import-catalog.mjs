import {createCredentialCatalog} from "../server/credential-catalog.mjs";
const source=process.argv[2];
if(!source){process.stderr.write("Uso: npm run import:catalog -- /caminho/catalogo-origem.json\n");process.exit(2);}
const catalog=createCredentialCatalog({filePath:process.env.CENTRAL_CATALOG_PATH||"/data/central/credential-catalog.json"});
try{
 const result=await catalog.importFrom(source);
 process.stdout.write(JSON.stringify(result)+"\n");
}catch(error){
 process.stderr.write(JSON.stringify({code:error?.code||"CREDENTIAL_IMPORT_FAILED",status:error?.status||500})+"\n");
 process.exitCode=1;
}
