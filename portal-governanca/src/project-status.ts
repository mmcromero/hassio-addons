import { projectIdsMatch } from './project-navigation';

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

type StatusTimelineEvent = { category: string; occurredAt: string; confidence?: string };
type StatusRecord = {
  type: string; projectId: string | null; status: string | null; createdAt: string;
  productStatus?: string | null; deliveryPhase?: string | null; observedAt?: string | null;
  summary?: string; sourceUrl?: string | null; version?: string | null;
};
type StatusRepository = {
  latestCommit?: { date: string | null } | null;
  openPulls?: { updatedAt: string; draft?: boolean }[];
  latestRelease?: { publishedAt: string | null; prerelease: boolean } | null;
  latestWorkflowRun?: { status: string; updatedAt: string } | null;
};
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

/**
 * Commit, PR, workflow, release and branch observations are Git activity only;
 * they never determine product maturity or prove an actual test/acceptance.
 * The lifecycle record is an explicit, evidence-backed decision in the ledger.
 * A separately recorded delivery phase does not revoke an operational baseline.
 */
export function getProjectStatus(
  projectId: string,
  _repositories: StatusRepository[],
  records: StatusRecord[],
  timeline: StatusTimelineEvent[],
  now = new Date().toISOString()
): ProjectStatusResult {
  const nowAt = validDate(now) ?? Date.now();
  const terminal = timeline.filter(event => ['project_end','project_cancelled'].includes(event.category)
    && event.confidence !== 'estimated' && event.confidence !== 'unknown'
    && validDate(event.occurredAt) !== null && Date.parse(event.occurredAt) <= nowAt)
    .sort((a,b) => Date.parse(b.occurredAt) - Date.parse(a.occurredAt))[0];
  if (terminal) {
    const cancelled = terminal.category === 'project_cancelled';
    return result(cancelled ? 'cancelled' : 'finished', cancelled ? 'paused' : 'complete',
      cancelled ? 'Cancelamento declarado explicitamente pelo proprietário.' : 'Encerramento declarado explicitamente pelo proprietário.',
      'Decisão terminal registrada no histórico.', terminal.occurredAt);
  }

  // API returns append-only rows newest first. Stable date sort retains ledger
  // order even when two records have the same server timestamp.
  const scoped = records.filter(row => projectIdsMatch(row.projectId, projectId)
    && validDate(row.createdAt) !== null && Date.parse(row.createdAt) <= nowAt);
  const decisions = scoped.filter(row => row.type === 'project_lifecycle'
    && httpsUrl(row.sourceUrl) && validDate(row.observedAt) !== null && Date.parse(row.observedAt!) <= nowAt)
    .sort((a,b) => Date.parse(b.createdAt) - Date.parse(a.createdAt));
  const product = decisions.find(row => known(productStatusLabels,row.productStatus));
  const delivery = decisions.find(row => known(deliveryPhaseLabels,row.deliveryPhase));
  const maturity = product && known(productStatusLabels,product.productStatus) ? product.productStatus : 'unknown';
  const phase = delivery && known(deliveryPhaseLabels,delivery.deliveryPhase) ? delivery.deliveryPhase : 'unknown';

  // Historical approvals remain evidence of the scoped homologation, but an
  // arbitrary historical PASS is not a release acceptance or operation proof.
  const prior = scoped.filter(row => row.type === 'homologation')
    .sort((a,b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))[0];
  const reason=product?.summary || (prior ? 'Existe registro histórico de homologação, mas não uma decisão de maturidade do produto. Verifique seu escopo e registre o estado com evidência.' :
      'Não há estado do produto comprovado e registrado no histórico. Atividade no Git não comprova seu ciclo de vida.');
  return result(maturity,phase,reason,delivery?.summary || 'A fase ainda não foi registrada com evidência.',
      product?.observedAt ?? null, httpsUrl(product?.sourceUrl), product?.version ?? null,
      delivery?.observedAt ?? null, httpsUrl(delivery?.sourceUrl));
}
