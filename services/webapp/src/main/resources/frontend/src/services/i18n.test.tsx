import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
  I18nProvider,
  t,
  useLocale,
  useLocaleSelector,
  useTranslation,
  type TranslationKey,
} from './i18n';

const STORAGE_KEY = 'batch-downloader.locale.v2';

function memoryStorage(): Storage {
  const values = new Map<string, string>();
  return {
    get length() { return values.size; },
    clear: () => values.clear(),
    getItem: (key) => values.get(key) ?? null,
    key: (index) => Array.from(values.keys())[index] ?? null,
    removeItem: (key) => values.delete(key),
    setItem: (key, value) => values.set(key, String(value)),
  };
}

function Message({ translationKey }: Readonly<{ translationKey: TranslationKey }>) {
  const translate = useTranslation();
  return <span>{translate(translationKey)}</span>;
}

function LocaleProbe() {
  const { selectLocale } = useLocaleSelector();
  return <><output data-testid="locale">{useLocale()}</output>
    <button onClick={() => selectLocale('en')}>English</button></>;
}

describe('I18nProvider', () => {
  afterEach(cleanup);
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(navigator, 'language', { configurable: true, value: 'es-ES' });
    const storage = memoryStorage();
    Object.defineProperty(window, 'localStorage', { configurable: true, value: storage });
    vi.stubGlobal('localStorage', storage);
  });

  it('detecta inglés del navegador y permite conservar un cambio manual', async () => {
    Object.defineProperty(navigator, 'language', { configurable: true, value: 'en-US' });
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 304 }));
    render(<I18nProvider fetcher={fetcher}><><Message translationKey="nav.home" /><LocaleProbe /></></I18nProvider>);
    expect(screen.getByTestId('locale')).toHaveTextContent('en');
    expect(screen.getByText('Home')).toBeInTheDocument();
    await waitFor(() => expect(fetcher).toHaveBeenCalledWith('/api/v1/locales/en', expect.anything()));
  });

  it.each([
    ['en', 'es-ES'],
    ['es', 'en-US'],
  ])('respeta el enlace en inglés o el navegador al abrir el catálogo (%s, %s)', async (htmlLang, browserLang) => {
    Object.defineProperty(navigator, 'language', { configurable: true, value: browserLang });
    const alternate = document.createElement('link');
    alternate.rel = 'alternate';
    alternate.hreflang = 'en';
    document.head.append(alternate);
    document.documentElement.lang = htmlLang;
    try {
      const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 304 }));
      render(<I18nProvider fetcher={fetcher}><LocaleProbe /></I18nProvider>);
      expect(screen.getByTestId('locale')).toHaveTextContent('en');
      await waitFor(() => expect(fetcher).toHaveBeenCalledWith('/api/v1/locales/en', expect.anything()));
    } finally {
      alternate.remove();
      document.documentElement.lang = 'es';
    }
  });

  it('cambia de español a inglés y guarda la preferencia', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 304 }));
    render(<I18nProvider fetcher={fetcher}><><Message translationKey="nav.home" /><LocaleProbe /></></I18nProvider>);
    fireEvent.click(screen.getByText('English'));
    expect(screen.getByText('Home')).toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}').locale).toBe('en');
  });

  it('cancela la revalidación anterior y descarta su respuesta al cambiar de idioma', async () => {
    let finishPrevious!: (response: Response) => void;
    const previous = new Promise<Response>((resolve) => { finishPrevious = resolve; });
    const fetcher = vi.fn<typeof fetch>().mockReturnValueOnce(previous)
      .mockResolvedValueOnce(new Response(null, { status: 304 }));
    render(<I18nProvider fetcher={fetcher}><><Message translationKey="nav.home" /><LocaleProbe /></></I18nProvider>);

    fireEvent.click(screen.getByRole('button', { name: 'English' }));
    expect(fetcher.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
    await act(async () => finishPrevious(new Response(JSON.stringify({ 'nav.home': 'Inicio obsoleto' }))));

    expect(screen.getByText('Home')).toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}').locale).toBe('en');
  });

  it('usa el caché en el primer render y revalida con su ETag', async () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
      etag: '"locale-1"',
      messages: { 'nav.home': 'Inicio guardado' },
    }));
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 304 }));

    render(
      <I18nProvider fetcher={fetcher}>
        <><Message translationKey="nav.home" /><LocaleProbe /></>
      </I18nProvider>,
    );

    expect(screen.getByText('Inicio guardado')).toBeInTheDocument();
    await waitFor(() => expect(fetcher).toHaveBeenCalledOnce());
    expect(fetcher.mock.calls[0]?.[0]).toBe('/api/v1/locales/es');
    expect(fetcher.mock.calls[0]?.[1]?.headers).toEqual({ 'If-None-Match': '"locale-1"' });
  });

  it('actualiza el árbol y el caché con un catálogo remoto válido', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(
      JSON.stringify({ 'nav.home': 'Portada remota' }),
      { status: 200, headers: { 'Content-Type': 'application/json', ETag: '"locale-2"' } },
    ));

    render(
      <I18nProvider fetcher={fetcher}>
        <Message translationKey="nav.home" />
      </I18nProvider>,
    );

    expect(screen.getByText('Inicio')).toBeInTheDocument();
    expect(await screen.findByText('Portada remota')).toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}')).toEqual({
      etag: '"locale-2"',
      locale: 'es',
      messages: { 'nav.home': 'Portada remota' },
    });
  });

  it('conserva el fallback empaquetado ante respuestas inválidas', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(
      JSON.stringify({ 'nav.home': 42 }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    ));

    render(
      <I18nProvider fetcher={fetcher}>
        <Message translationKey="nav.home" />
      </I18nProvider>,
    );

    expect(screen.getByText('Inicio')).toBeInTheDocument();
    await waitFor(() => expect(fetcher).toHaveBeenCalledOnce());
    expect(screen.getByText('Inicio')).toBeInTheDocument();
    expect(window.localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('mantiene la función estática aislada del estado del provider', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(
      JSON.stringify({ 'nav.home': 'Portada remota' }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    ));

    render(
      <I18nProvider fetcher={fetcher}>
        <Message translationKey="nav.home" />
      </I18nProvider>,
    );

    expect(await screen.findByText('Portada remota')).toBeInTheDocument();
    expect(t('nav.home')).toBe('Inicio');
  });
});
