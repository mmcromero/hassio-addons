// @vitest-environment happy-dom
import {describe,it,expect,vi} from "vitest";
import {externalProfilesPanel,mountExternalProfiles} from "../src/external-profiles";

describe("formulário de credenciais externas",()=>{
 it("envia apenas uma tentativa, limpa valores e exige consulta após falha ambígua",async()=>{
  document.body.innerHTML=externalProfilesPanel();
  const form=document.querySelector<HTMLFormElement>("form")!;
  const fieldset=form.querySelector<HTMLFieldSetElement>("fieldset")!;
  const secret=form.querySelector<HTMLInputElement>("[data-external-value]")!;
  const proof=form.querySelector<HTMLInputElement>("[data-external-proof]")!;
  const mode=form.querySelector<HTMLSelectElement>('[name="operation"]')!;
  const profile=form.querySelector<HTMLInputElement>('[name="profile"]')!;
  expect(fieldset.disabled).toBe(true);
  expect(secret.name).toBe("");
  expect(proof.name).toBe("");
  const sent:Record<string,unknown>[]=[];
  const send=vi.fn(async (input:Record<string,unknown>)=>{
   sent.push({...input});
   throw Error("INDETERMINATE");
  });
  mountExternalProfiles(form,send);
  mode.value="store";
  mode.dispatchEvent(new Event("change"));
  profile.value="a".repeat(32);
  secret.value="synthetic-secret";
  proof.value="synthetic-proof";
  expect([...new FormData(form).values()]).not.toContain(secret.value);
  form.dispatchEvent(new Event("submit",{cancelable:true}));
  form.dispatchEvent(new Event("submit",{cancelable:true}));
  await vi.waitFor(()=>expect(form.textContent).toContain("Consulte os perfis"));
  expect(send).toHaveBeenCalledTimes(1);
  expect(sent).toEqual([{operation:"store",profile:"a".repeat(32),value:"synthetic-secret",reauth:"synthetic-proof"}]);
  expect(secret.value).toBe("");
  expect(proof.value).toBe("");
  expect(form.innerHTML).not.toContain("synthetic-secret");
 });
});
