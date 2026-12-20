import type { BundleResponse, CatalogResponse } from '../types/catalog';

/** Revalida el ETag para que el navegador no repita un respaldo literal aún en caché. */
export function searchCacheMode(search: URLSearchParams): RequestCache {
  return search.get('searchMode') === 'semantic' && search.has('query') ? 'no-cache' : 'default';
}

export function semanticUnavailable({ degradedReason }: CatalogResponse | BundleResponse) {
  return degradedReason === 'semantic_service_unavailable' || degradedReason === 'semantic_index_unavailable';
}

/** Reintenta una sola vez la página visible y conserva los resultados literales si falla la red. */
export async function loadSearchPage<T extends CatalogResponse | BundleResponse>(
  load: () => Promise<T>, signal: AbortSignal, pending?: Promise<T>,
): Promise<T> {
  const page = await (pending ? pending.catch(load) : load());
  if (signal.aborted || !semanticUnavailable(page)) return page;
  return load().catch(() => page);
}
