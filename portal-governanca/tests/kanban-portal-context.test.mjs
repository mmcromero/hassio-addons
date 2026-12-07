import {it,expect} from 'vitest';
import {kanbanContext,isKanbanReady} from '../src/tools-view.ts';
import {lookupTool} from '../server/tool-registry.mjs';

const repo='mmcromero/artesao';
const p='artesao';
const approved={contractVersion:'1.0',targets:[{projectId:p,repository:repo}]};
it('manda só o projeto atual quando confirmado pelas duas aplicações',()=>{
  const scope={projectId:p,repositories:[repo,'mmcromero/outro']};
  expect(kanbanContext(scope,approved)).toEqual({type:'portal-tool-context',toolId:'central-kanban',contractVersion:'1.0',projectId:p,repository:repo});
  expect(kanbanContext({...scope,projectId:'outro'},approved)).toBeNull();
  expect(kanbanContext({...scope,repositories:['mmcromero/alheio']},approved)).toBeNull();
  expect(kanbanContext(scope,{...approved,targets:[...approved.targets,...approved.targets]})).toBeNull();
  expect(lookupTool('central-kanban').slug).toBe('45c28620_central_kanban');
});
it('ignora mensagens de outro frame, outra origem ou contrato desconhecido',()=>{
  const frame={};
  const data={type:'portal-tool-ready',toolId:'central-kanban',contractVersion:'1.0'};
  const origin='https://ha.test';
  expect(isKanbanReady({source:frame,origin,data},frame,origin)).toBe(true);
  expect(isKanbanReady({source:{},origin,data},frame,origin)).toBe(false);
  expect(isKanbanReady({source:frame,origin:'https://other.test',data},frame,origin)).toBe(false);
  expect(isKanbanReady({source:frame,origin,data:{...data,toolId:'other'}},frame,origin)).toBe(false);
});
