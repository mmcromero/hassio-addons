import {describe,it,expect} from "vitest";
import {resolveWritePolicy} from "../server/write-policy.mjs";
describe("gates independentes de escrita da Central",()=>{
 it("inicia com todas as escritas desabilitadas",()=>expect(resolveWritePolicy({})).toEqual({metadataWritesEnabled:false,secretWritesEnabled:false}));
 it("permite metadados sem liberar segredos",()=>expect(resolveWritePolicy({CENTRAL_METADATA_WRITES_ENABLED:"true"})).toEqual({metadataWritesEnabled:true,secretWritesEnabled:false}));
 it("não permite segredos quando o catálogo está bloqueado",()=>expect(resolveWritePolicy({CENTRAL_SECRET_WRITES_ENABLED:"true"})).toEqual({metadataWritesEnabled:false,secretWritesEnabled:false}));
 it("libera ambos somente com os dois gates",()=>expect(resolveWritePolicy({CENTRAL_METADATA_WRITES_ENABLED:"true",CENTRAL_SECRET_WRITES_ENABLED:"true"})).toEqual({metadataWritesEnabled:true,secretWritesEnabled:true}));
});
