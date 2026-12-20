import { AsyncContent } from '../../components/AsyncContent';
import { useAsyncResource } from '../../hooks/useAsyncResource';
import { BundleActivity } from '../../components/BundleActivity';
import { useAuth } from '../../auth/AuthContext';
import { ArrowLeft, Boxes, ChevronDown, Copy, SlidersHorizontal } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { fetchBundle } from '../../api/bundles';
import { fetchAppDetails } from '../../api/catalogApps';
import { isCatalogAppSelectable } from '../../catalogSelection';
import { AppDetailExpander } from '../../components/AppDetailExpander';
import { lazyNamed } from '../../routing/lazyNamed';
import { AppMiniIcon } from '../../components/AppMiniIcon';
import { BundleDownloadButton } from '../../components/BundleDownloadButton';
import { DownloadButton } from '../../components/DownloadButton';
import { OperatingSystemList } from '../../components/OperatingSystemIcons';
import { useTranslation } from '../../services/i18n';
import type { AppDetails, OperatingSystem } from '../../types/catalog';
import { useBundlePlatform } from './useBundlePlatform';
const AppDetailsPanel = lazyNamed(() => import('../../components/AppDetailsPanel'), 'AppDetailsPanel');

export function BundleDetailPage() {
  const { account } = useAuth();
  const t = useTranslation();
  const { slug } = useParams();
  const resource = useAsyncResource(() => fetchBundle(slug!), { scope: `${slug}:${account?.id ?? 'anonymous'}` });
  const bundle = resource.data;
  const [expandedAppId, setExpandedAppId] = useState<string | null>(null);
  const [details, setDetails] = useState<AppDetails | null>(null);
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [detailRevision, setDetailRevision] = useState(0);
  const [detailsError, setDetailsError] = useState(false);
  const { operatingSystem, setOperatingSystem } = useBundlePlatform();
  const [sourcesBySystem, setSourcesBySystem] = useState<Partial<Record<OperatingSystem, Record<string, string>>>>({});
  const [selectionLocked, setSelectionLocked] = useState(false);

  useEffect(() => {
    setExpandedAppId(null);
    setSourcesBySystem({});
    setSelectionLocked(false);
  }, [slug]);

  useEffect(() => {
    if (!expandedAppId) return;
    const controller = new AbortController();
    setDetails(null);
    setDetailsError(false);
    setLoadingDetails(true);
    fetchAppDetails(expandedAppId, controller.signal)
      .then((value) => { if (!controller.signal.aborted) setDetails(value); })
      .catch(() => { if (!controller.signal.aborted) setDetailsError(true); })
      .finally(() => { if (!controller.signal.aborted) setLoadingDetails(false); });
    return () => controller.abort();
  }, [expandedAppId, detailRevision]);

  if (!bundle) return <main className="content-page">
    <AsyncContent {...resource} hasData={false} onRetry={resource.refresh} errorMessage={t('bundle.loadError')}>{null}</AsyncContent>
  </main>;

  const availableSystems = bundle.platformAvailability.length
    ? bundle.platformAvailability.map((item) => item.operatingSystem)
    : bundle.operatingSystems;
  const selectedSystem = operatingSystem && availableSystems.includes(operatingSystem)
    ? operatingSystem : availableSystems[0] ?? null;
  const customizePath = `/bundles/${encodeURIComponent(bundle.slug)}/customize`;
  const selectedSources = selectedSystem ? sourcesBySystem[selectedSystem] ?? {} : {};

  function selectSource(appId: string, sourceRef: string | null) {
    if (!selectedSystem) return;
    setSourcesBySystem((current) => {
      const sources = { ...current[selectedSystem] };
      if (sourceRef) sources[appId] = sourceRef;
      else delete sources[appId];
      return { ...current, [selectedSystem]: sources };
    });
  }

  return (
    <main className="content-page bundle-detail-page">
      <Link className="bundle-back-link" to="/catalog/bundles">
        <ArrowLeft size={17} aria-hidden="true" />{t('bundle.catalog.title')}
      </Link>
      {resource.error ? <AsyncContent {...resource} hasData onRetry={resource.refresh} errorMessage={t('bundle.loadError')}>{null}</AsyncContent> : null}
      <header className="bundle-detail-header">
        <div className="bundle-detail-heading">
          <span className="bundle-icon"><Boxes size={24} aria-hidden="true" /></span>
          <h1>{bundle.name}</h1>
          <p>{bundle.description || t('bundle.fallbackDescription')}</p>
          <div className="bundle-detail-meta">
            <span className="bundle-detail-count">{t(bundle.appCount === 1 ? 'bundle.appsCount.one' : 'bundle.appsCount', { count: bundle.appCount })}</span>
            {bundle.tags.length ? <div className="tag-list">
              {bundle.tags.map((tag) => <span className="tag-chip" key={tag}>{tag}</span>)}
            </div> : null}
          </div>
          <BundleActivity key={`${bundle.id}:${account?.id ?? "anonymous"}`} bundle={bundle} />
        </div>
        <div className="bundle-download-panel">
          <BundleDownloadButton
            key={bundle.id}
            bundleId={bundle.id}
            bundleName={bundle.name}
            appCount={bundle.appCount}
            operatingSystems={bundle.operatingSystems}
            platformAvailability={bundle.platformAvailability}
            selectedOperatingSystem={selectedSystem}
            onOperatingSystemChange={setOperatingSystem}
            onSelectionLockedChange={setSelectionLocked}
            sourceSelections={selectedSources}
          />
          <Link className="secondary-button" to={`${customizePath}${selectedSystem ? `?os=${selectedSystem}` : ''}`}>
            <SlidersHorizontal size={17} aria-hidden="true" />{t('bundle.draft.customize')}
          </Link>
          {account?.role === 'USER' && bundle.visibility !== 'private'
            ? <Link className="bundle-clone-link" to={`${customizePath}?clone=1${selectedSystem ? `&os=${selectedSystem}` : ''}`}>
              <Copy size={17} aria-hidden="true" />{t('bundle.draft.clone')}
            </Link> : null}
        </div>
      </header>
      <section className="bundle-app-list" aria-labelledby="bundle-app-list-title">
        <h2 id="bundle-app-list-title">{t('bundle.includedApps')}</h2>
        {bundle.apps.map((app) => {
          const expanded = expandedAppId === app.id;
          const detailsId = `bundle-app-details-${app.id}`;
          return <div className={`bundle-app-entry ${expanded ? 'app-detail-row-open' : ''}`} key={app.id}>
            <div className="bundle-app-row">
              <AppMiniIcon app={app} />
              <div>
                <strong>
                  <button
                    className="bundle-app-details-toggle"
                    type="button"
                    aria-expanded={expanded}
                    aria-controls={detailsId}
                    onClick={() => setExpandedAppId(expanded ? null : app.id)}
                  >{app.name}</button>
                </strong>
                <small>{app.publisher || '-'}</small>
              </div>
              <OperatingSystemList operatingSystems={app.operatingSystems} />
              <DownloadButton appId={app.id} appName={app.name}
                sourceRef={selectedSources[app.id]} operatingSystem={selectedSystem ?? undefined}
                disabled={!isCatalogAppSelectable(app) || Boolean(selectedSystem && !app.operatingSystems.includes(selectedSystem))} />
              <button className="details-toggle" type="button" aria-expanded={expanded}
                aria-controls={detailsId}
                aria-label={t(expanded ? 'catalog.details.close' : 'catalog.details.open', { name: app.name })}
                onClick={() => setExpandedAppId(expanded ? null : app.id)}>
                <ChevronDown size={20} />
              </button>
            </div>
            <AppDetailExpander expanded={expanded} id={detailsId}>
              {detailsError ? <div className="error-banner" role="alert"><p>{t('catalog.error.detail')}</p>
                <button className="secondary-button" type="button" onClick={() => setDetailRevision((value) => value + 1)}>{t('common.retry')}</button></div> : (
                <AppDetailsPanel app={details?.id === app.id ? details : null}
                  loading={expanded && loadingDetails} operatingSystem={selectedSystem ?? undefined}
                  selectedSourceRef={selectedSources[app.id] ?? null}
                  onSourceSelect={(sourceRef) => selectSource(app.id, sourceRef)}
                  selectionDisabled={selectionLocked}
                  extraActions={selectedSources[app.id] ? <button className="secondary-button" type="button"
                    disabled={selectionLocked} onClick={() => selectSource(app.id, null)}>{t('bundle.resetInstaller')}</button> : null} />
              )}
            </AppDetailExpander>
          </div>;
        })}
      </section>
    </main>
  );
}
