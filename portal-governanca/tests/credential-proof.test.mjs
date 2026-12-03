import {createHash} from "node:crypto";
import {expect,it} from "vitest";
import {createCredentialProof} from "../server/credential-proof.mjs";

it("requires fresh TLS peer observations and confirms denial only after grant removal",async()=>{
 let now=1000;
 const proof=createCredentialProof(()=>now);
 const bearer="a".repeat(64),lease_id="b".repeat(32),credential_id=lease_id.slice(0,16);
 const token_hash=createHash("sha256").update(bearer).digest("hex");
 const request={nonce:"c".repeat(32),lease_id,credential_id,token_hash,mode:"used"};
 let grants=[{tokenHash:token_hash,expiresAt:90000}];
 const load=async()=>grants;
 const connection={headers:{authorization:"Bearer "+bearer}};
 expect(await proof.verify(request,load)).toBeNull();
 proof.observe(connection,200);
 expect(await proof.verify(request,load)).toEqual({
  nonce:request.nonce,lease_id,credential_id,observation:"used",
 });
 expect(await proof.verify({...request,credential_id:"wrong"},load)).toBeNull();
 grants=[];
 expect(await proof.verify({...request,mode:"used"},load)).toBeNull();
 expect(await proof.verify({...request,mode:"denied"},load)).toBeNull();
 now++;
 proof.observe(connection,401);
 expect((await proof.verify({...request,mode:"denied"},load)).observation).toBe("denied");
 now+=60001;
 expect(await proof.verify({...request,mode:"delivered"},load)).toBeNull();
});
