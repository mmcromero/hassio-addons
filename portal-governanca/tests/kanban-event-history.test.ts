import {afterEach, describe, expect, it, vi} from "vitest";
import {getAgentEvents} from "../src/api/client.js";

const event=(eventId:string,createdAt:string)=>({eventId,createdAt,agentId:"codex"});
const older={events:[event("old","2026-12-04T17:55:00Z"),event("same","2026-12-04T18:00:00Z")],total:2,lastUpdated:"2026-12-04T18:00:00Z"};
const newer={events:[event("new","2026-12-08T00:00:00Z"),event("same","2026-12-04T18:00:00Z")],total:2,lastUpdated:"2026-12-08T00:00:00Z"};
function stub(ingressBase:string){
 vi.stubGlobal("document",{baseURI:"https://ha.local/api/hassio_ingress/portal/"});
 const fetcher=vi.fn(async (input:URL)=>{
  if(input.pathname.endsWith("/tools/central-kanban"))return Response.json({id:"central-kanban",ingressBase});
  return Response.json(input.pathname.includes("/kanban/")?newer:older);
 });
 vi.stubGlobal("fetch",fetcher);
 return fetcher;
}
afterEach(()=>vi.unstubAllGlobals());
describe("Histórico dos eventos",()=>{
 it("mantém eventos antigos e novos, sem duplicar, e aplica o limite depois de ordenar",async()=>{
  const fetcher=stub("/api/hassio_ingress/kanban/");
  const r=await getAgentEvents({project:"portal-governanca",limit:2});
  expect(r.events.map(x=>x.eventId)).toEqual(["new","same"]);
  expect(r.total).toBe(3);
  expect(r.lastUpdated).toBe(newer.lastUpdated);
  expect(fetcher.mock.calls.map(([url])=>url.href).filter(url=>url.includes("project=portal-governanca"))).toHaveLength(2);
 });
 it("preserva o histórico do Portal e não consulta um destino inválido",async()=>{
  const fetcher=stub("//externo.invalid/");
  const r=await getAgentEvents();
  expect(r.events.map(x=>x.eventId)).toEqual(["old","same"]);
  expect(r.centralHistoryUnavailable).toBe(true);
  expect(fetcher.mock.calls.every(([url])=>url.hostname==="ha.local")).toBe(true);
  expect(fetcher).toHaveBeenCalledTimes(2);
 });
});
