// Materialize the distribution manifest from a locally built ARM64 OCI layout.
import {createHash} from "node:crypto";
import {mkdir,readFile,writeFile} from "node:fs/promises";
import path from "node:path";

const [layout,repository,revision,destination]=process.argv.slice(2);
if(!layout||!destination||
   !/^[a-z0-9.-]+(?::[0-9]+)?(?:\/[a-z0-9_.-]+)+$/.test(repository||"")||
   !/^[a-f0-9]{40}$/.test(revision||"")){
 throw Error("Usage: node scripts/prepare-addon-manifest.mjs OCI_DIR REGISTRY/REPOSITORY SOURCE_SHA OUTPUT_DIR");
}

const sha256=data=>"sha256:"+createHash("sha256").update(data).digest("hex");
async function readDescriptor({digest,size}){
 if(!/^sha256:[a-f0-9]{64}$/.test(digest))throw Error("Invalid OCI digest");
 const data=await readFile(path.join(layout,"blobs","sha256",digest.slice(7)));
 if(data.length!==size||sha256(data)!==digest)throw Error("OCI descriptor verification failed");
 return JSON.parse(data);
}

const index=JSON.parse(await readFile(path.join(layout,"index.json"),"utf8"));
const descriptors=index.manifests.filter(({mediaType,platform})=>
 mediaType==="application/vnd.oci.image.manifest.v1+json"&&
 (!platform||(platform.os==="linux"&&platform.architecture==="arm64")));
if(descriptors.length!==1)throw Error("Expected precisely one Linux ARM64 image manifest");
const [descriptor]=descriptors;
const imageManifest=await readDescriptor(descriptor);
const imageConfig=await readDescriptor(imageManifest.config);
if(imageConfig.os!=="linux"||imageConfig.architecture!=="arm64"||
   imageConfig.config?.Labels?.["org.opencontainers.image.revision"]!==revision)
 throw Error("Image platform or source revision mismatch");

const readSource=name=>readFile(new URL("../"+name,import.meta.url));
const sourceConfig=(await readSource("config.yaml")).toString("utf8");
const packageVersion=JSON.parse(await readSource("package.json")).version;
const lock=JSON.parse(await readSource("package-lock.json"));
if(sourceConfig.match(/^version: "([^"]+)"$/m)?.[1]!==packageVersion||
   lock.version!==packageVersion||lock.packages?.[""]?.version!==packageVersion||
   /^image:/m.test(sourceConfig))throw Error("Invalid source version or manifest");
const assets={};
for(const [name,expected] of Object.entries({
 "icon.png":"a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a",
 "logo.png":"7e500016222b0a5bf395be8ed17447edeb3e2af9"
})){
 const data=await readSource(name);
 const blob=createHash("sha1").update("blob "+data.length+"\0").update(data).digest("hex");
 if(blob!==expected)throw Error("Official asset mismatch: "+name);
 assets[name]=blob;
}

const image=repository+"@"+descriptor.digest;
// The Supervisor supplies config.version as the tag when pulling and inspecting.
const manifest=sourceConfig.trimEnd()+"\nimage: "+JSON.stringify(repository)+"\n";
const evidence={revision,version:packageVersion,platform:"linux/arm64",image,registryTag:repository+":"+packageVersion,imageConfigDigest:imageManifest.config.digest,
 manifestSha256:sha256(manifest),layers:imageManifest.layers.map(layer=>layer.digest),officialAssetGitBlobs:assets};
await mkdir(destination,{recursive:true});
await writeFile(path.join(destination,"config.yaml"),manifest);
await writeFile(path.join(destination,"BUILD-PROVENANCE.json"),JSON.stringify(evidence,null,2)+"\n");
console.log(JSON.stringify(evidence));
