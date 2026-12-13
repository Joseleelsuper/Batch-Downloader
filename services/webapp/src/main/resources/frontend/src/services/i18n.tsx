import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import accountBundles from '@batch-locales/es/account-bundles.json';
import accountDashboard from '@batch-locales/es/account-dashboard.json';
import accountLayout from '@batch-locales/es/account-layout.json';
import accountProfile from '@batch-locales/es/account-profile.json';
import adminApps from '@batch-locales/es/admin-apps.json';
import adminAudit from '@batch-locales/es/admin-audit.json';
import adminBundles from '@batch-locales/es/admin-bundles.json';
import adminDashboard from '@batch-locales/es/admin-dashboard.json';
import adminLayout from '@batch-locales/es/admin-layout.json';
import adminScraper from '@batch-locales/es/admin-scraper.json';
import adminSemantic from '@batch-locales/es/admin-semantic.json';
import adminShared from '@batch-locales/es/admin-shared.json';
import authenticationShared from '@batch-locales/es/authentication-shared.json';
import bundleDetail from '@batch-locales/es/bundle-detail.json';
import catalogPage from '@batch-locales/es/catalog.json';
import downloads from '@batch-locales/es/downloads.json';
import linuxInstaller from '@batch-locales/es/linux-installer.json';
import facetDirectory from '@batch-locales/es/facet-directory.json';
import home from '@batch-locales/es/home.json';
import legal from '@batch-locales/es/legal.json';
import login from '@batch-locales/es/login.json';
import magicLinkEmail from '@batch-locales/es/magic-link-email.json';
import errorPage from '@batch-locales/es/error.json';
import shared from '@batch-locales/es/shared.json';
import softwareRequests from '@batch-locales/es/software-requests.json';

const bundledMessages = {
  ...softwareRequests,
  ...shared,
  ...home,
  ...legal,
  ...errorPage,
  ...catalogPage,
  ...facetDirectory,
  ...bundleDetail,
  ...downloads,
  ...linuxInstaller,
  ...authenticationShared,
  ...login,
  ...magicLinkEmail,
  ...accountLayout,
  ...accountDashboard,
  ...accountBundles,
  ...accountProfile,
  ...adminLayout,
  ...adminDashboard,
  ...adminApps,
  ...adminBundles,
  ...adminScraper,
  ...adminSemantic,
  ...adminAudit,
  ...adminShared,
} as const;

const englishPages = import.meta.glob<Record<string, string>>('@batch-locales/en/*.json', {
  eager: true,
  import: 'default',
});

export type TranslationKey = keyof typeof bundledMessages;
export type TranslationParams = Readonly<Record<string, string | number>>;
export type Translator = (key: TranslationKey | string, params?: TranslationParams) => string;

type TranslationCatalog = Readonly<Record<TranslationKey, string>>;
type LocaleFetcher = typeof fetch;

interface StoredLocale {
  locale?: string;
  etag?: string;
  messages: Partial<Record<TranslationKey, string>>;
}

interface LocaleState {
  locale: string;
  catalog: TranslationCatalog;
  etag?: string;
}

interface I18nProviderProps {
  children: ReactNode;
  fetcher?: LocaleFetcher;
}

const STORAGE_KEY = 'batch-downloader.locale.v2';
const DEFAULT_LOCALE = 'es';
const REQUEST_TIMEOUT_MS = 1_800;
const BUNDLED_CATALOG: TranslationCatalog = Object.freeze({ ...bundledMessages });
const ENGLISH_CATALOG: TranslationCatalog = Object.freeze({
  ...BUNDLED_CATALOG,
  ...Object.assign({}, ...Object.values(englishPages)),
});
const BUNDLED_KEYS = new Set<string>(Object.keys(BUNDLED_CATALOG));
const DEFAULT_FETCHER: LocaleFetcher = (...args) => fetch(...args);

function parseMessages(value: unknown): Partial<Record<TranslationKey, string>> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;

  const parsed: Partial<Record<TranslationKey, string>> = {};
  for (const [key, message] of Object.entries(value)) {
    if (!BUNDLED_KEYS.has(key) || typeof message !== 'string') return null;
    parsed[key as TranslationKey] = message;
  }
  return parsed;
}

function mergedCatalog(locale: string, messages?: Partial<Record<TranslationKey, string>>): TranslationCatalog {
  return Object.freeze({ ...(locale === 'en' ? ENGLISH_CATALOG : BUNDLED_CATALOG), ...messages });
}

function validLocale(value: unknown): string {
  return value === 'en' ? 'en' : DEFAULT_LOCALE;
}

function initialLocale(): LocaleState {
  // Solo el enlace traducido explícito cambia la detección inicial del navegador.
  if (typeof document !== 'undefined' && document.documentElement.lang === 'en'
    && document.head.querySelector('link[rel="alternate"][hreflang="en"]')) {
    return { locale: 'en', catalog: mergedCatalog('en') };
  }
  const language = typeof navigator === 'undefined' ? DEFAULT_LOCALE : navigator.language.toLowerCase();
  const locale = language === 'en' || language.startsWith('en-') ? 'en' : DEFAULT_LOCALE;
  return { locale, catalog: mergedCatalog(locale) };
}

function readStoredLocale(): LocaleState {
  if (typeof window === 'undefined') return initialLocale();

  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (!stored) return initialLocale();
    const candidate = JSON.parse(stored) as { locale?: unknown; etag?: unknown; messages?: unknown };
    const messages = parseMessages(candidate.messages);
    if (!messages) return initialLocale();
    const selected = validLocale(candidate.locale);
    return {
      locale: selected,
      catalog: mergedCatalog(selected, messages),
      etag: typeof candidate.etag === 'string' ? candidate.etag : undefined,
    };
  } catch {
    return initialLocale();
  }
}

function persistLocale(locale: StoredLocale): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(locale));
  } catch {
    // El almacenamiento es una optimización; nunca debe impedir el arranque.
  }
}

function formatMessage(
  catalog: TranslationCatalog,
  key: TranslationKey | string,
  params?: TranslationParams,
): string {
  const text = catalog[key as TranslationKey] ?? key;
  if (!params) return text;
  return text.replace(/\{(\w+)}/g, (_, name: string) => String(params[name] ?? `{${name}}`));
}

/** Traduce sin React usando exclusivamente el catálogo empaquetado e inmutable. */
export const t: Translator = (key, params) => formatMessage(BUNDLED_CATALOG, key, params);

const I18nContext = createContext<Translator>(t);

/**
 * Mantiene el catálogo activo dentro del árbol React, aplica el caché local de
 * forma síncrona y revalida en segundo plano sin bloquear el primer renderizado.
 */
export function I18nProvider({ children, fetcher = DEFAULT_FETCHER }: Readonly<I18nProviderProps>) {
  const [locale, setLocale] = useState<LocaleState>(readStoredLocale);
  const revalidationEtag = useRef(locale.etag);

  useEffect(() => {
    document.documentElement.lang = locale.locale;
  }, [locale.locale]);

  useEffect(() => {
    const controller = new AbortController();
    const supportsNativeTimeout = typeof AbortSignal.any === 'function' && typeof AbortSignal.timeout === 'function';
    const timeout = supportsNativeTimeout ? undefined : window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    const signal = supportsNativeTimeout
      ? AbortSignal.any([controller.signal, AbortSignal.timeout(REQUEST_TIMEOUT_MS)])
      : controller.signal;

    async function refreshLocale() {
      try {
        const response = await fetcher(`/api/v1/locales/${encodeURIComponent(locale.locale)}`, {
          credentials: 'include',
          headers: revalidationEtag.current
            ? { 'If-None-Match': revalidationEtag.current }
            : undefined,
          signal,
        });
        if (response.status === 304) return;
        if (!response.ok) throw new Error(`locale_request_failed_${response.status}`);

        const messages = parseMessages(await response.json() as unknown);
        if (!messages) throw new Error('invalid_locale_catalog');

        const nextLocale: LocaleState = {
          locale: locale.locale,
          catalog: mergedCatalog(locale.locale, messages),
          etag: response.headers.get('ETag') ?? undefined,
        };
        if (signal.aborted) return;
        revalidationEtag.current = nextLocale.etag;
        setLocale(nextLocale);
        persistLocale({ locale: nextLocale.locale, etag: nextLocale.etag, messages });
      } catch {
        // Red, timeout o respuesta inválida: conservar el catálogo vigente.
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void refreshLocale();
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [fetcher, locale.locale]);

  const translator = useMemo<Translator>(
    () => (key, params) => formatMessage(locale.catalog, key, params),
    [locale.catalog],
  );

  const selectLocale = (value: string) => {
    const selected = validLocale(value);
    if (selected === locale.locale) return;
    revalidationEtag.current = undefined;
    setLocale({ locale: selected, catalog: mergedCatalog(selected) });
    persistLocale({ locale: selected, messages: {} });
  };

  return <I18nContext.Provider value={translator}>
    <LocaleContext.Provider value={{ locale: locale.locale, selectLocale }}>{children}</LocaleContext.Provider>
  </I18nContext.Provider>;
}

const LocaleContext = createContext({ locale: DEFAULT_LOCALE, selectLocale: (_value: string) => {} });

export function useTranslation(): Translator {
  return useContext(I18nContext);
}

/** Devuelve el locale capturado por el proveedor para asociarlo a eventos asíncronos. */
export function useLocale(): string {
  return useContext(LocaleContext).locale;
}

export function useLocaleSelector() {
  return useContext(LocaleContext);
}
