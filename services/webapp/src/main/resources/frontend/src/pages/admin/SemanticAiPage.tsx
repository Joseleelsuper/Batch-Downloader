import { AsyncContent } from '../../components/AsyncContent';
import { useAsyncResource } from '../../hooks/useAsyncResource';
import { BrainCircuit, CheckCircle2, RefreshCw, XCircle } from 'lucide-react';
import { ApiRequestError } from '../../api/http';
import { usePollingTask } from '../../hooks/usePollingTask';
import { ModelLibrary } from './ModelLibrary';
import { fetchSemanticModels, fetchSemanticOverview } from '../../api/semanticAdmin';
import { useLocale, useTranslation, type Translator } from '../../services/i18n';
import type { SemanticOverview } from '../../types/semanticAdmin';

export function SemanticAiPage() {
  const t = useTranslation();
  const resource = useAsyncResource(() => fetchSemanticOverview());
  const library = useAsyncResource(() => fetchSemanticModels());
  const overview = resource.data;
  function refresh() {
    resource.refresh();
    library.refresh();
  }
  usePollingTask({
    enabled: library.data?.status === 'pending' && !library.loading,
    intervalMs: 5000,
    task: async () => refresh(),
  });
  return (
    <section className="admin-panel semantic-admin">
      <SemanticHeader loading={resource.loading || library.loading} onRefresh={refresh} t={t} />
      <AsyncContent {...resource} hasData={overview !== undefined} onRetry={resource.refresh}
        errorMessage={resource.error ? errorMessage(t, resource.error) : undefined}>
        {overview ? <SemanticOverviewContent overview={overview} t={t} /> : null}
      </AsyncContent>
      <AsyncContent {...library} hasData={library.data !== undefined} onRetry={library.refresh}
        errorMessage={t('semantic.library.loadError')}>
        {library.data && <ModelLibrary library={library.data} refresh={refresh} />}
      </AsyncContent>
    </section>
  );
}

function SemanticHeader({
  loading,
  onRefresh,
  t,
}: Readonly<{ loading: boolean; onRefresh: () => void; t: Translator }>) {
  return (
    <header className="semantic-admin-header">
      <div className="semantic-admin-title">
        <BrainMark />
        <div>
          <h2>{t('semantic.title')}</h2>
          <p>{t('semantic.subtitle')}</p>
        </div>
      </div>
      <button className="secondary-button" type="button" onClick={() => void onRefresh()} disabled={loading}>
        <RefreshCw size={16} aria-hidden="true" />
        {t('semantic.refresh')}
      </button>
    </header>
  );
}

function SemanticOverviewContent({
  overview,
  t,
}: Readonly<{ overview: SemanticOverview; t: Translator }>) {
  const locale = useLocale();
  const index = overview.index;
  const coverage = index && index.expected > 0
    ? `${integer(index.indexed, locale)} / ${integer(index.expected, locale)} (${percent(index.indexed / index.expected, locale)})`
    : t('semantic.index.noData');
  const statusOk = overview.status === 'ok';
  const incompleteIndexDetail = index && index.indexed > 0
    ? t('semantic.index.partial') : t('semantic.index.incomplete');
  return (
    <>
      <div className="semantic-admin-summary">
        <span className={`semantic-badge ${statusOk ? 'semantic-badge-success' : 'semantic-badge-warning'}`}>
          {statusOk ? <CheckCircle2 size={14} aria-hidden="true" /> : <XCircle size={14} aria-hidden="true" />}
          {statusOk ? t('semantic.status.ok') : t('semantic.status.degraded')}
        </span>
        <span>{overview.database ? t('semantic.status.databaseReady') : t('semantic.status.databaseUnavailable')}</span>
      </div>
      <div className="semantic-admin-grid">
        <StatusCard
          title={t('semantic.model.title')}
          value={overview.model?.version ?? t('semantic.model.missing')}
          detail={modelDetail(t, overview)}
        />
        <StatusCard
          title={t('semantic.search.title')}
          value={overview.searchReady ? t('semantic.status.searchReady') : t('semantic.status.searchUnavailable')}
          detail={overview.searchReady ? t('semantic.search.available') : t('semantic.search.fallback')}
          tone={overview.searchReady ? 'success' : 'warning'}
        />
        <StatusCard
          title={t('semantic.index.title')}
          value={coverage}
          detail={index?.complete ? t('semantic.index.complete') : incompleteIndexDetail}
          tone={index?.complete ? 'success' : 'warning'}
        />
        <StatusCard
          title={t('semantic.indexer.title')}
          value={overview.indexer?.healthy ? t('semantic.indexer.healthy') : t('semantic.indexer.unhealthy')}
          detail={overview.indexer?.reason ?? t('semantic.indexer.missing')}
          tone={overview.indexer?.healthy ? 'success' : 'warning'}
        />
      </div>
    </>
  );
}

function StatusCard({
  title,
  value,
  detail,
  tone = 'neutral',
}: Readonly<{
  title: string;
  value: string;
  detail: string;
  tone?: 'neutral' | 'success' | 'warning';
}>) {
  return (
    <article className={`semantic-admin-card semantic-card-${tone}`}>
      <span>{title}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  );
}

function BrainMark() {
  return <span className="semantic-admin-mark"><BrainCircuit size={24} aria-hidden="true" /></span>;
}

function modelDetail(t: Translator, overview: SemanticOverview): string {
  const model = overview.model;
  if (!model) return t('semantic.model.missing');
  const dimensions = model.dimensions ? `${model.dimensions} ${t('semantic.model.dimensions')}` : '';
  const artifact = model.artifactReady ? t('semantic.model.ready') : t('semantic.model.missing');
  return [dimensions, artifact].filter(Boolean).join(' · ');
}

function integer(value: number, locale: string): string {
  return Math.round(value).toLocaleString(locale);
}

function percent(value: number, locale: string): string {
  return value.toLocaleString(locale, { style: 'percent', maximumFractionDigits: 1 });
}

function errorMessage(t: Translator, cause: unknown): string {
  if (cause instanceof ApiRequestError) return t('semantic.error.load');
  return t('semantic.error.load');
}
