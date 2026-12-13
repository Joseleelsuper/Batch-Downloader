import { requestJson } from './http';
import type { ModelOptions, SemanticModels, SemanticOverview } from '../types/semanticAdmin';

export function fetchSemanticOverview(): Promise<SemanticOverview> {
  return requestJson<SemanticOverview>('/api/v1/admin/semantic/overview');
}

const modelsPath = '/api/v1/admin/semantic/models';

export function fetchSemanticModels(): Promise<SemanticModels> {
  return requestJson<SemanticModels>(modelsPath);
}

export function uploadSemanticModel(file: File, options: ModelOptions) {
  const params = new URLSearchParams({ ...options, minimumSimilarity: String(options.minimumSimilarity) });
  return requestJson<{ id: string }>(`${modelsPath}?${params}`, {
    method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: file,
  });
}

export function activateSemanticModel(id: string) {
  return requestJson<{ id: string }>(`${modelsPath}/${encodeURIComponent(id)}/activate?confirmed=true`, {
    method: 'POST',
  });
}
