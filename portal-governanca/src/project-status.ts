export type ProjectLifecycleStatus = 'development' | 'homologation' | 'operation' | 'paused' | 'discontinued' | 'finished' | 'cancelled' | 'unknown';
export type DeliveryPhase = 'development' | 'testing' | 'homologation' | 'maintenance' | 'paused' | 'complete' | 'unknown';
type Variant = 'info' | 'warning' | 'success' | 'neutral' | 'error';

export const productStatusLabels: Record<ProjectLifecycleStatus, string> = {
  development: 'EM DESENVOLVIMENTO', homologation: 'EM HOMOLOGAÇÃO', operation: 'EM OPERAÇÃO',
  paused: 'PAUSADO', discontinued: 'DESCONTINUADO', finished: 'FINALIZADO',
  cancelled: 'CANCELADO', unknown: 'STATUS NÃO IDENTIFICADO'
};
export const deliveryPhaseLabels: Record<DeliveryPhase, string> = {
  development: 'EM DESENVOLVIMENTO', testing: 'EM TESTE', homologation: 'EM HOMOLOGAÇÃO',
  maintenance: 'MANUTENÇÃO', paused: 'PAUSADA', complete: 'CONCLUÍDA', unknown: 'NÃO IDENTIFICADA'
};
const productVariants: Record<ProjectLifecycleStatus, Variant> = {
  development: 'info', homologation: 'warning', operation: 'success', paused: 'neutral',
  discontinued: 'neutral', finished: 'neutral', cancelled: 'error', unknown: 'neutral'
};
const phaseVariants: Record<DeliveryPhase, Variant> = {
  development: 'info', testing: 'warning', homologation: 'warning', maintenance: 'info',
  paused: 'neutral', complete: 'success', unknown: 'neutral'
};

export type ProjectStatusResult = {
  status: ProjectLifecycleStatus; label: string; variant: Variant; reason: string;
  evidenceAt: string | null; sourceUrl: string | null; version: string | null;
  phase: DeliveryPhase; phaseLabel: string; phaseVariant: Variant; phaseReason: string;
  phaseEvidenceAt: string | null; phaseSourceUrl: string | null;
};

export type LifecycleDimension = { state: string; summary: string; sourceUrl: string; observedAt: string; responsible: string; environment?: string | null; version?: string | null };
export type MarkerLifecycle = { product?: LifecycleDimension | {invalid:true} | null; delivery?: LifecycleDimension | {invalid:true} | null };
type StatusRepository = { fullName?: string; lifecycle?: MarkerLifecycle | null };
const validDate = (value?: string | null): number | null => {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
};
const known = <T extends string>(map: Record<T, string>, value: string | null | undefined): value is T =>
  typeof value === 'string' && Object.hasOwn(map, value);
const httpsUrl = (value: string | null | undefined): string | null => {
  if (!value) return null;
  try { const url = new URL(value); return url.protocol === 'https:' && !url.username && !url.password ? url.href : null; }
  catch { return null; }
};

function result(status: ProjectLifecycleStatus, phase: DeliveryPhase, reason: string, phaseReason: string,
  evidenceAt: string | null = null, sourceUrl: string | null = null, version: string | null = null, phaseEvidenceAt: string | null = null, phaseSourceUrl: string | null = null): ProjectStatusResult {
  return { status, label: productStatusLabels[status], variant: productVariants[status], reason,
    evidenceAt, sourceUrl, version, phase, phaseLabel: deliveryPhaseLabels[phase], phaseVariant: phaseVariants[phase], phaseReason, phaseEvidenceAt, phaseSourceUrl };
}

/** The current states come exclusively from the canonical Git marker; ledger and timeline
 * remain historical evidence and cannot override a missing, invalid or conflicting marker. */
export function getProjectStatus(
  _projectId: string,
  repositories: StatusRepository[],
  _records: unknown[],
  _timeline: unknown[],
  now = new Date().toISOString()
): ProjectStatusResult {
  const declared = repositories.filter(repo => repo.lifecycle != null);
  const unknownReason = declared.length===0
    ? 'O JSON canônico .portal-governanca.json não contém o ciclo de vida.'
    : 'Mais de um marcador declara ciclo de vida; resolva a fonte canônica no Git.';
  if (declared.length!==1) return result('unknown','unknown',unknownReason,unknownReason);
  const marker=declared[0].lifecycle!;
  const observed=(d:LifecycleDimension|{invalid:true}|null|undefined):d is LifecycleDimension=>
    Boolean(d && !('invalid' in d) && validDate(d.observedAt)!==null && Date.parse(d.observedAt)<=(validDate(now)??Date.now()) && httpsUrl(d.sourceUrl) && typeof d.summary==='string' && d.summary.trim() && typeof d.responsible==='string' && d.responsible.trim());
  const product=observed(marker.product)&&known(productStatusLabels,marker.product.state) ? marker.product:null;
  const phase=observed(marker.delivery)&&known(deliveryPhaseLabels,marker.delivery.state) ? marker.delivery:null;
  const maturity=product&&known(productStatusLabels,product.state)?product.state:'unknown';
  const delivery=phase&&known(deliveryPhaseLabels,phase.state)?phase.state:'unknown';
  return result(maturity,delivery,product?.summary||'Estado ausente ou inválido no JSON canônico.',phase?.summary||'Fase ausente ou inválida no JSON canônico.',
    product?.observedAt??null,httpsUrl(product?.sourceUrl),product?.version??null,phase?.observedAt??null,httpsUrl(phase?.sourceUrl));
}
