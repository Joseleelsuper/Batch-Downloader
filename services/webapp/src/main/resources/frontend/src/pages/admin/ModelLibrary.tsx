import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Upload } from 'lucide-react';
import { ApiRequestError } from '../../api/http';
import { activateSemanticModel, uploadSemanticModel } from '../../api/semanticAdmin';
import { useLocale, useTranslation } from '../../services/i18n';
import type { AvailableModel, SemanticModels } from '../../types/semanticAdmin';

export function ModelLibrary({ library, refresh }: Readonly<{ library: SemanticModels; refresh: () => void }>) {
  const t = useTranslation();
  const locale = useLocale();
  const [formOpen, setFormOpen] = useState(false);
  const [candidate, setCandidate] = useState<AvailableModel>();
  const dialog = useRef<HTMLDialogElement>(null);
  const [activating, setActivating] = useState(false);
  const [activationError, setActivationError] = useState(false);
  const [uploaded, setUploaded] = useState('');
  const opener = useRef<HTMLButtonElement>(null);
  const pending = library.status === 'pending';

  useEffect(() => {
    if (candidate) dialog.current?.showModal();
  }, [candidate]);

  function closeForm(version = '') {
    setFormOpen(false);
    requestAnimationFrame(() => opener.current?.focus());
    if (version) {
      setUploaded(version);
      refresh();
    }
  }

  async function activate(model: AvailableModel) {
    setActivating(true);
    setActivationError(false);
    setUploaded('');
    try {
      await activateSemanticModel(model.id);
    } catch {
      setActivationError(true);
    } finally {
      setActivating(false);
      refresh();
    }
  }

  return <section className="semantic-library" aria-labelledby="library-title">
    <header>
      <h3 id="library-title">{t('semantic.library.title')}</h3>
      <button ref={opener} className="secondary-button" type="button" aria-expanded={formOpen}
        hidden={formOpen} onClick={() => { setUploaded(''); setFormOpen(true); }}>
        <Upload size={16} aria-hidden="true" />{t('semantic.library.upload')}
      </button>
    </header>
    {formOpen && <ModelUpload onClose={closeForm} />}
    <div role="status">
      {uploaded && <p>{t('semantic.library.uploaded', { name: uploaded })}</p>}
      {pending && <p>{t('semantic.library.pending')}</p>}
      {library.status === 'failed' && <p className="semantic-error">{t('semantic.library.failed')}</p>}
    </div>
    {activationError && <p className="semantic-error" role="alert">{t('semantic.library.activationError')}</p>}
    {!library.models.length && <p>{t('semantic.library.empty')}</p>}
    <ul>
      {library.models.map((model) => {
        const selected = model.id === library.selectedId;
        const retry = selected && library.status === 'failed';
        return <li key={model.id}>
          <div>
            <strong>{model.version}</strong>
            <p>{model.dimensions} {t('semantic.model.dimensions')} · {t('semantic.library.similarity')}{' '}
              {model.minimumSimilarity.toLocaleString(locale, { maximumFractionDigits: 8 })}</p>
          </div>
          {selected && !retry
            ? <span className={`semantic-badge semantic-badge-${pending ? 'warning' : 'success'}`}>
              {pending ? t('semantic.library.indexing') : t('semantic.library.selected')}
            </span>
            : <button className="secondary-button compact-button" type="button"
              disabled={pending || activating || formOpen} onClick={() => setCandidate(model)}
              aria-label={t(retry ? 'semantic.library.retryName' : 'semantic.library.activateName', { name: model.version })}>
              {retry ? t('common.retry') : t('semantic.library.activate')}
            </button>}
        </li>;
      })}
    </ul>
    <dialog ref={dialog} className="admin-danger-dialog semantic-confirm" aria-labelledby="model-confirm"
      aria-describedby="model-impact" onClose={(event) => {
        const confirmed = event.currentTarget.returnValue === 'activate';
        event.currentTarget.returnValue = '';
        setCandidate(undefined);
        if (confirmed && candidate) void activate(candidate);
      }}>
      <form method="dialog">
        <h1 id="model-confirm">{t('semantic.library.confirm', { name: candidate?.version ?? '' })}</h1>
        <p id="model-impact">{t('semantic.library.impact')}</p>
        <footer>
          <button className="secondary-button" type="submit" value="cancel">{t('common.cancel')}</button>
          <button className="primary-button" type="submit" value="activate">{t('semantic.library.reindex')}</button>
        </footer>
      </form>
    </dialog>
  </section>;
}

function ModelUpload({ onClose }: Readonly<{ onClose: (version?: string) => void }>) {
  const t = useTranslation();
  const [uploading, setUploading] = useState(false);
  const [version, setVersion] = useState('');
  const [error, setError] = useState('');
  const picker = useRef<HTMLInputElement>(null);
  useEffect(() => { picker.current?.focus(); }, []);
  const duplicate = error === 'duplicate_model';
  const fileError = !!error && !duplicate && error !== 'uploadFailed' && error !== 'model_upload_busy';

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const file = picker.current?.files?.[0];
    if (!file || !file.size || !/\.zip$/i.test(file.name)) {
      setError('invalid_model_zip');
      return;
    }
    if (file.size > 2 * 1024 ** 3) {
      setError('model_too_large');
      return;
    }
    setError('');
    setUploading(true);
    try {
      await uploadSemanticModel(file, {
        version: version.trim(), minimumSimilarity: Number(data.get('similarity')),
        queryPrefix: String(data.get('query')), passagePrefix: String(data.get('passage')),
      });
      onClose(version.trim());
    } catch (cause) {
      setError(uploadError(cause));
      setUploading(false);
    }
  }

  return <form className="semantic-upload" onSubmit={(event) => void submit(event)}>
    <p id="model-help">{t('semantic.library.help')}</p>
    <div className="admin-app-field semantic-zip">
      <label htmlFor="model-zip">{t('semantic.library.file')}</label>
      <input ref={picker} id="model-zip" type="file" name="zip" required accept=".zip,application/zip" disabled={uploading}
        aria-invalid={fileError} aria-describedby={fileError ? 'model-help model-error' : 'model-help'}
        onChange={(event) => {
          setError('');
          setVersion(event.target.files?.[0]?.name.replace(/\.zip$/i, '').slice(0, 200) ?? '');
        }} />
    </div>
    <div className="admin-app-field">
      <label htmlFor="model-version">{t('semantic.model.version')}</label>
      <input id="model-version" type="text" required maxLength={200} pattern=".*\S.*" disabled={uploading}
        aria-invalid={duplicate} aria-describedby={duplicate ? 'model-error' : undefined}
        value={version} onChange={(event) => { setVersion(event.target.value); if (duplicate) setError(''); }} />
    </div>
    <div className="admin-app-field">
      <label htmlFor="model-similarity">{t('semantic.library.threshold')}</label>
      <input id="model-similarity" type="number" name="similarity" required min={-1} max={1} step="any"
        disabled={uploading} />
    </div>
    <p id="prefix-help">{t('semantic.library.prefixHelp')}</p>
    <div className="admin-app-field">
      <label htmlFor="model-query">{t('semantic.library.query')}</label>
      <input id="model-query" name="query" maxLength={1000} aria-describedby="prefix-help" disabled={uploading} />
    </div>
    <div className="admin-app-field">
      <label htmlFor="model-passage">{t('semantic.library.passage')}</label>
      <input id="model-passage" name="passage" maxLength={1000} aria-describedby="prefix-help" disabled={uploading} />
    </div>
    <div aria-live="polite">
      {error && <p id="model-error" className="semantic-error">{t('semantic.library.' + error)}</p>}
      {uploading && <p>{t('semantic.library.uploading')}</p>}
    </div>
    <footer>
      <button className="primary-button" type="submit" disabled={uploading}>{t('semantic.library.save')}</button>
      <button className="secondary-button" type="button" disabled={uploading} onClick={() => onClose()}>{t('common.cancel')}</button>
    </footer>
  </form>;
}

function uploadError(cause: unknown) {
  if (cause instanceof ApiRequestError) {
    if (cause.status === 413) return 'model_too_large';
    if (['duplicate_model', 'invalid_model_zip', 'unsupported_model_file', 'model_too_large',
      'unsupported_model_module', 'semantic_model_manifest_dimensions_invalid', 'invalid_model',
      'model_upload_busy'].includes(cause.code)) return cause.code;
  }
  return 'uploadFailed';
}
