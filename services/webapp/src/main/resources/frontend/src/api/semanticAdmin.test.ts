import { beforeEach, describe, expect, it, vi } from 'vitest';
import { requestJson } from './http';
import { activateSemanticModel, fetchSemanticModels, fetchSemanticOverview, uploadSemanticModel } from './semanticAdmin';

vi.mock('./http', () => ({ requestJson: vi.fn() }));

describe('semantic status client', () => {
  beforeEach(() => vi.mocked(requestJson).mockReset());

  it('consulta el resumen administrativo', async () => {
    vi.mocked(requestJson).mockResolvedValue({ status: 'ok' });

    await fetchSemanticOverview();

    expect(requestJson).toHaveBeenCalledWith('/api/v1/admin/semantic/overview');
  });

  it('envía el ZIP sin convertir a JSON y codifica los parámetros', async () => {
    const file = new File(['zip'], 'sample.zip');
    await uploadSemanticModel(file, {
      version: 'E5+A', minimumSimilarity: 0.82, queryPrefix: 'query: ', passagePrefix: '',
    });
    expect(requestJson).toHaveBeenCalledWith(
      '/api/v1/admin/semantic/models?version=E5%2BA&minimumSimilarity=0.82&queryPrefix=query%3A+&passagePrefix=',
      { method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: file },
    );
  });

  it('separa consulta y activación confirmada', async () => {
    await fetchSemanticModels();
    await activateSemanticModel('current');
    expect(requestJson).toHaveBeenCalledWith('/api/v1/admin/semantic/models');
    expect(requestJson).toHaveBeenCalledWith('/api/v1/admin/semantic/models/current/activate?confirmed=true', {
      method: 'POST',
    });
  });
});
