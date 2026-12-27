import { describe, expect, it } from "vitest";
import { getProjectStatus } from "../src/project-status.ts";
import { normalizeProjectLifecycle,makeLifecyclePatch,selectLifecycleRepository } from "../server/project-lifecycle.mjs";
const stamp="2026-12-25T00:00:00.000Z",now="2026-12-27T00:00:00.000Z";
const evidence={summary:"Operação comprovada",sourceUrl:"https://github.com/mmcromero/demo/issues/1",observedAt:stamp,responsible:"Marco",environment:"Home Assistant",version:"1.0"};
const marker={product:{state:"operation",...evidence},delivery:{state:"maintenance",...evidence}};
const repository=(lifecycle=marker)=>({fullName:"mmcromero/demo",lifecycle});
const status=(refs=[repository()],ledger=[],timeline=[])=>getProjectStatus("demo",refs,ledger,timeline,now);
describe("ciclo de vida na fonte canônica Git",()=>{
 it("lê ambos estados do marcador",()=>expect(status()).toMatchObject({status:"operation",phase:"maintenance",label:"EM OPERAÇÃO",version:"1.0",sourceUrl:evidence.sourceUrl}));
 it("não usa ledger antigo para substituir estado do marcador",()=>expect(status([repository(null)],[{type:"project_lifecycle",productStatus:"operation"}],[{category:"project_end",occurredAt:stamp,confidence:"confirmed"}])).toMatchObject({status:"unknown",phase:"unknown"}));
 it("estado inválido não elimina dimensão válida",()=>expect(status([repository(normalizeProjectLifecycle({...marker,product:{...marker.product,state:"bogus"}}))])).toMatchObject({status:"unknown",phase:"maintenance"}));
 it("rejeita data futura, URL imprópria e ambiente ausente",()=>{for(const product of [{...marker.product,observedAt:"2027-01-01T00:00:00Z"},{...marker.product,sourceUrl:"javascript:alert(1)"},{...marker.product,environment:null}])expect(status([repository(normalizeProjectLifecycle({...marker,product},Date.parse(now)))]).status).toBe("unknown")});
 it("múltiplas declarações impedem escolha arbitrária",()=>expect(status([repository(),{fullName:"mmcromero/other",lifecycle:marker}])).toMatchObject({status:"unknown",phase:"unknown"}));
 it("aceita marcador único entre repositórios agrupados",()=>{const refs=[{fullName:"mmcromero/other",lifecycle:null},repository()];expect(status(refs).status).toBe("operation");expect(selectLifecycleRepository(refs)?.fullName).toBe("mmcromero/demo")});
 it("preserva evidência anterior ao alterar só fase",()=>{const patch=makeLifecyclePatch(marker,{deliveryPhase:"testing",...evidence,summary:"Teste da melhoria",sourceUrl:"https://github.com/mmcromero/demo/issues/2"},Date.parse(now));expect(patch.product.summary).toBe(evidence.summary);expect(patch.delivery.state).toBe("testing");expect(status([repository(patch)])).toMatchObject({status:"operation",phase:"testing",phaseReason:"Teste da melhoria"})});
 it("não permite reabertura terminal sem procedimento",()=>expect(()=>makeLifecyclePatch({...marker,product:{...marker.product,state:"cancelled"}},{productStatus:"operation",...evidence})).toThrow());
 it("não converte atividade em status",()=>expect(status([{fullName:"mmcromero/demo",latestCommit:{date:stamp},openPulls:[{}]}])).toMatchObject({status:"unknown",phase:"unknown"}));
});
