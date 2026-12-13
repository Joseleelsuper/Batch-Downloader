import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiRequestError } from '../../api/http';
import * as semanticApi from '../../api/semanticAdmin';
import { SemanticAiPage } from './SemanticAiPage';
import type { SemanticOverview } from '../../types/semanticAdmin';

vi.mock('../../api/semanticAdmin', () => ({
  fetchSemanticOverview: vi.fn(),
  fetchSemanticModels: vi.fn(),
  uploadSemanticModel: vi.fn(),
  activateSemanticModel: vi.fn(),
}));

const healthyOverview: SemanticOverview = {
  service: 'semantic-service',
  status: 'ok',
  database: true,
  searchReady: true,
  model: { version: 'local-model-v1', dimensions: 768, artifactReady: true },
  index: {
    indexVersion: 'index-v1',
    expected: 10,
    indexed: 10,
    complete: true,
    builtAt: '2026-09-15T10:00:00Z',
  },
  indexer: { present: true, healthy: true, reason: 'ok', consecutiveFailures: 0 },
};

const model = {
  id: 'alternate', version: 'alternate-v2', dimensions: 384,
  minimumSimilarity: 0.6, queryPrefix: '', passagePrefix: '',
};

describe('SemanticAiPage', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  beforeEach(() => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockReset();
    vi.mocked(semanticApi.fetchSemanticModels).mockReset().mockResolvedValue({
      models: [model], selectedId: 'current', status: 'ready',
    });
    vi.mocked(semanticApi.uploadSemanticModel).mockReset();
    vi.mocked(semanticApi.activateSemanticModel).mockReset();
  });

  it('muestra el modelo, la cobertura y la disponibilidad semántica', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockResolvedValue(healthyOverview);

    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);

    expect(await screen.findByText('local-model-v1')).toBeInTheDocument();
    expect(screen.getByText(/10 \/ 10/)).toBeInTheDocument();
    expect(screen.getByText('Búsqueda semántica disponible')).toBeInTheDocument();
    expect(screen.getByText('Saludable')).toBeInTheDocument();
  });

  it('permite actualizar el estado y representa una degradación', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview)
      .mockResolvedValueOnce(healthyOverview)
      .mockResolvedValueOnce({
        ...healthyOverview,
        status: 'degraded',
        searchReady: false,
        index: { ...healthyOverview.index, indexed: 4, complete: false },
      });

    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);
    await screen.findByText('local-model-v1');
    fireEvent.click(screen.getByRole('button', { name: 'Actualizar' }));

    await waitFor(() => expect(screen.getByText('Búsqueda semántica no disponible')).toBeInTheDocument());
    expect(screen.getByText(/4 \/ 10/)).toBeInTheDocument();
    expect(semanticApi.fetchSemanticOverview).toHaveBeenCalledTimes(2);
  });

  it('distingue cobertura parcial de indisponibilidad de la búsqueda', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockResolvedValue({
      ...healthyOverview,
      index: { ...healthyOverview.index, indexed: 4, complete: false },
    });

    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);

    expect(await screen.findByText('Búsqueda semántica disponible')).toBeInTheDocument();
    expect(screen.getByText(/4 \/ 10/)).toBeInTheDocument();
    expect(screen.getByText('Cobertura parcial: la búsqueda utiliza las aplicaciones ya indexadas.')).toBeInTheDocument();
    expect(screen.queryByText('Core usará la búsqueda literal de respaldo.')).not.toBeInTheDocument();
  });

  it('expone un error de carga sin ocultar el título', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockRejectedValue(new Error('offline'));

    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);

    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo consultar el estado semántico.');
    expect(screen.getByText('IA semántica')).toBeInTheDocument();
  });

  it('propone la versión del ZIP y conserva los espacios de los prefijos sin activar', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockResolvedValue(healthyOverview);
    vi.mocked(semanticApi.uploadSemanticModel).mockResolvedValue({ id: 'new' });
    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'Subir modelo' }));
    const file = new File(['zip'], 'modelo.zip', { type: 'application/zip' });
    fireEvent.change(screen.getByLabelText('Archivo ZIP del modelo'), { target: { files: [file] } });
    expect(screen.getByLabelText('Versión')).toHaveValue('modelo');
    fireEvent.change(screen.getByLabelText(/Similitud mínima/), { target: { value: '0.82' } });
    fireEvent.change(screen.getByLabelText('Prefijo de consulta'), { target: { value: 'query: ' } });
    fireEvent.submit(screen.getByRole('button', { name: 'Validar y guardar' }).closest('form')!);
    expect(await screen.findByText(/Se ha guardado/)).toBeInTheDocument();
    expect(semanticApi.uploadSemanticModel).toHaveBeenCalledWith(file, {
      version: 'modelo', minimumSimilarity: 0.82, queryPrefix: 'query: ', passagePrefix: '',
    });
    expect(semanticApi.activateSemanticModel).not.toHaveBeenCalled();
  });

  it('vincula el rechazo de una versión duplicada al campo editable', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockResolvedValue(healthyOverview);
    vi.mocked(semanticApi.uploadSemanticModel).mockRejectedValue(new ApiRequestError(409, 'duplicate_model'));
    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'Subir modelo' }));
    const file = new File(['zip'], 'modelo.zip');
    fireEvent.change(screen.getByLabelText('Archivo ZIP del modelo'), { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText(/Similitud mínima/), { target: { value: '0' } });
    fireEvent.submit(screen.getByRole('button', { name: 'Validar y guardar' }).closest('form')!);
    expect(await screen.findByText(/Ya hay un modelo/)).toBeInTheDocument();
    expect(screen.getByLabelText('Versión')).toHaveAttribute('aria-describedby', 'model-error');
  });

  it('solo solicita la reindexación tras confirmar y muestra su estado', async () => {
    vi.mocked(semanticApi.fetchSemanticOverview).mockResolvedValue(healthyOverview);
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
      configurable: true, value(this: HTMLDialogElement) { this.setAttribute('open', ''); },
    });
    render(<MemoryRouter><SemanticAiPage /></MemoryRouter>);
    const activate = await screen.findByRole('button', { name: 'Activar alternate-v2' });
    fireEvent.click(activate);
    const dialog = screen.getByRole<HTMLDialogElement>('dialog', { name: /alternate-v2/ });
    fireEvent(dialog, new Event('close'));
    expect(semanticApi.activateSemanticModel).not.toHaveBeenCalled();
    vi.mocked(semanticApi.fetchSemanticModels).mockResolvedValue({
      models: [model], selectedId: model.id, status: 'pending',
    });
    fireEvent.click(activate);
    dialog.returnValue = 'activate';
    fireEvent(dialog, new Event('close'));
    expect(semanticApi.activateSemanticModel).toHaveBeenCalledWith(model.id);
    expect(await screen.findByText('Reindexando')).toBeInTheDocument();
  });
});
