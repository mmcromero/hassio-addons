// The first permanent contract is explicitly limited to the existing private fixture.
// Do not mix static grants or unapproved projects into the managed direct channel.
const operations=new Set(["discover","get_board","get_card","verify","ensure_board","add_issue","edit_draft","move","reorder","configure_columns"]);
export const fixtureBoard="PVT_kwHOAINYaM4BuQbZ";
export function validateDirectPilotGrants(staticGrants,dynamic){
 if(!Array.isArray(staticGrants)||staticGrants.length!==0||!Array.isArray(dynamic)||dynamic.length>2||
    dynamic.some(g=>g.actor!=="homologacao-17"||g.projectId!=="poc-kanban-mcp-001"||
      g.repository!=="mmcromero/poc-kanban-mcp-001"||g.repositoryId!=="R_kgDOWD-y9Q"||
      !Array.isArray(g.operations)||!g.operations.length||g.operations.some(x=>!operations.has(x))))throw Error("DIRECT_PILOT_SCOPE");
 return dynamic;
}
export function restrictDirectPilotDomain(domain){
 return {async dispatch(scope,op,args){
  validateDirectPilotGrants([],[scope]);
  if(!operations.has(op)||!scope.operations.includes(op))throw Error("DIRECT_PILOT_SCOPE");
  return domain.dispatch({...scope,expectedBoardId:fixtureBoard},op,args);
 }};
}
