import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { Link, MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as accountApi from '../../api/account';
import * as catalogAppsApi from '../../api/catalogApps';
import { ApiRequestError } from '../../api/http';
import { AuthProvider, useAuth } from '../../auth/AuthContext';
import { t } from '../../services/i18n';
import type { AuthUser, CatalogApp } from '../../types/catalog';
import {
  AccountBundlesPage,
  AccountLayout,
  AdminLoginPage,
  BundleEditorPage,
  DashboardPage,
  ProfilePage,
  UserLoginPage,
} from './AccountPages';

const user: AuthUser = {
  id: '00000000-0000-0000-0000-000000000123',
  username: 'person',
  email: 'person@example.com',
  emailVerified: true,
  role: 'USER',
  createdAt: '2026-08-08T00:00:00Z',
};

const app: CatalogApp = {
  id: '00000000-0000-0000-0000-000000000321',
  slug: 'sample-app',
  packageId: 'Example.Sample',
  name: 'Sample App',
  publisher: 'Example',
  tags: [],
  operatingSystems: ['windows'],
  sourceLabel: 'Official',
  resolutionStatus: 'direct',
  validationStatus: 'valid',
  downloadable: true,
  updatedAt: '2026-08-08T00:00:00Z',
};

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}{location.hash}</output>;
}

function ProfileAfterAuthentication() {
  const auth = useAuth();
  return auth.status === 'authenticated' ? <ProfilePage /> : <p>checking</p>;
}

function renderProfile() {
  vi.mocked(accountApi.me).mockResolvedValue(user);
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true, value(this: HTMLDialogElement) { this.setAttribute('open', ''); },
  });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', {
    configurable: true, value(this: HTMLDialogElement) { this.removeAttribute('open'); },
  });
  return render(
    <MemoryRouter initialEntries={['/dashboard/profile']}>
      <AuthProvider><Routes>
        <Route path="/dashboard/profile" element={<ProfileAfterAuthentication />} />
        <Route path="/login" element={<LocationProbe />} />
      </Routes></AuthProvider>
    </MemoryRouter>,
  );
}

describe('account flows', () => {
  beforeEach(() => {
    vi.spyOn(accountApi, 'me').mockResolvedValue(null);
    vi.spyOn(accountApi, 'logout').mockResolvedValue(undefined);
    vi.spyOn(accountApi, 'adminLogout').mockResolvedValue(undefined);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('solicita un enlace de acceso sin contraseña', async () => {
    const request = vi.spyOn(accountApi, 'requestMagicLink').mockResolvedValue(undefined);
    const { container } = render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthProvider>
          <Routes><Route path="/login" element={<UserLoginPage />} /></Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(container.querySelector('input[type="password"]')).toBeNull();
    expect(screen.getByRole('heading', { name: 'Inicia sesión' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: t('account.email') })).toHaveAttribute('autocomplete', 'email');
    expect(screen.queryByText('Te enviaremos un enlace de acceso de un solo uso. No necesitas contraseña.')).toBeNull();
    fireEvent.change(container.querySelector('input[type="email"]')!, {
      target: { value: 'person@example.com' },
    });
    fireEvent.submit(container.querySelector('form')!);

    await waitFor(() => expect(request).toHaveBeenCalledWith('person@example.com', 'es'));
    expect(await screen.findByText(t('account.magic.sent'))).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent(t('account.magic.sent'));
    expect(screen.getByRole('link', { name: t('account.adminLogin.link') })).toHaveClass('auth-switch-link');
    expect(screen.getByRole('link', { name: t('account.magic.privacyLink') })).toHaveAttribute('href', '/privacy');
    expect(screen.getByRole('link', { name: t('account.magic.termsLink') })).toHaveAttribute('href', '/terms');
  });

  it('valida el correo y traduce los errores al solicitar el enlace', async () => {
    const request = vi.spyOn(accountApi, 'requestMagicLink').mockRejectedValue(
      new ApiRequestError(429, 'rate_limited'),
    );
    const { container } = render(
      <MemoryRouter><AuthProvider><UserLoginPage /></AuthProvider></MemoryRouter>,
    );
    const email = container.querySelector('input[type="email"]')!;

    fireEvent.submit(container.querySelector('form')!);
    expect(screen.getByText(t('account.email.invalid'))).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(t('account.email.invalid'));
    expect(email).toHaveAttribute('aria-describedby', 'login-email-error');
    expect(email).toHaveAttribute('aria-invalid', 'true');
    expect(request).not.toHaveBeenCalled();

    fireEvent.change(email, { target: { value: `${'a'.repeat(245)}@example.com` } });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(email).not.toHaveAttribute('aria-invalid');
    expect(email).not.toHaveAttribute('aria-describedby');
    fireEvent.submit(container.querySelector('form')!);
    expect(screen.getByText(t('account.email.tooLong'))).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();

    fireEvent.change(email, { target: { value: 'person@example.com' } });
    fireEvent.submit(container.querySelector('form')!);
    expect(await screen.findByText(t('account.error.rate_limited'))).toBeInTheDocument();
    expect(email).not.toHaveAttribute('aria-invalid');
  });

  it('acepta un enlace recibido con /login ya abierto y espera la confirmación', async () => {
    const confirm = vi.spyOn(accountApi, 'confirmMagicLink').mockResolvedValue(user);
    render(<MemoryRouter initialEntries={['/login']}><AuthProvider>
      <Link to="/login#token=new-link">Abrir enlace</Link>
      <UserLoginPage /><LocationProbe />
    </AuthProvider></MemoryRouter>);

    fireEvent.click(screen.getByRole('link', { name: 'Abrir enlace' }));
    const button = await screen.findByRole('button', { name: t('account.magic.confirm') });
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/login$/);
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.click(button);
    await waitFor(() => expect(confirm).toHaveBeenCalledWith('new-link'));
  });

  it('consume el token del fragmento, lo elimina de la URL y conserva el destino', async () => {
    const confirm = vi.spyOn(accountApi, 'confirmMagicLink').mockResolvedValue(user);
    render(
      <MemoryRouter initialEntries={[{
        pathname: '/login',
        hash: '#token=secret-token',
        state: { from: { pathname: '/dashboard' } },
      }]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<><UserLoginPage /><LocationProbe /></>} />
            <Route path="/dashboard" element={<LocationProbe />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByTestId('location')).not.toHaveTextContent('token='));
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: t('account.magic.confirm') }));
    await waitFor(() => expect(confirm).toHaveBeenCalledWith('secret-token'));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/dashboard'));
    expect(screen.getByTestId('location')).not.toHaveTextContent('token=');
  });

  it('mantiene el acceso administrativo con contraseña', async () => {
    const admin = { ...user, username: 'admin', role: 'ADMIN' as const };
    const login = vi.spyOn(accountApi, 'adminLogin').mockResolvedValue(admin);
    const { container } = render(
      <MemoryRouter initialEntries={['/admin/login']}>
        <AuthProvider>
          <Routes>
            <Route path="/admin/login" element={<AdminLoginPage />} />
            <Route path="/admin" element={<LocationProbe />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );
    expect(screen.getByRole('heading', { name: t('account.adminLogin.title') })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: t('account.userLogin.link') })).toHaveClass('auth-switch-link');
    const inputs = container.querySelectorAll('input');
    fireEvent.change(inputs[0], { target: { value: 'admin' } });
    fireEvent.change(inputs[1], { target: { value: 'secret' } });
    fireEvent.submit(container.querySelector('form')!);
    await waitFor(() => expect(login).toHaveBeenCalledWith('admin', 'secret'));
    expect(await screen.findByTestId('location')).toHaveTextContent('/admin');
  });

  it('valida la contraseña administrativa antes de enviarla', async () => {
    const login = vi.spyOn(accountApi, 'adminLogin').mockResolvedValue({
      ...user, username: 'admin', role: 'ADMIN',
    });
    const { container } = render(
      <MemoryRouter><AuthProvider><AdminLoginPage /></AuthProvider></MemoryRouter>,
    );
    const password = container.querySelector('input[type="password"]')!;

    fireEvent.submit(container.querySelector('form')!);
    expect(await screen.findByText(t('account.password.required'))).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();

    fireEvent.change(password, { target: { value: 'x'.repeat(73) } });
    fireEvent.submit(container.querySelector('form')!);
    expect(await screen.findByText(t('account.password.tooLong'))).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
  });

  it('renderiza un dashboard vacío sin inventar actividad', async () => {
    vi.spyOn(accountApi, 'fetchDashboard').mockResolvedValue({
      account: user,
      counts: { bundles: 0, publicBundles: 0, privateBundles: 0, downloads: 0 },
      recentDownloads: [],
      recentBundles: [],
    });
    render(<MemoryRouter><AuthProvider><DashboardPage /></AuthProvider></MemoryRouter>);

    expect(await screen.findByText(t('account.dashboard.title', { username: 'person' })))
      .toBeInTheDocument();
    expect(screen.getByText(t('account.downloads.empty'))).toBeInTheDocument();
    expect(screen.getByText(t('account.bundles.empty'))).toBeInTheDocument();
  });

  it('crea un bundle privado usando el catálogo disponible', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
      configurable: true, value(this: HTMLDialogElement) { this.setAttribute('open', ''); },
    });
    Object.defineProperty(HTMLDialogElement.prototype, 'close', {
      configurable: true, value(this: HTMLDialogElement) { this.removeAttribute('open'); },
    });
    vi.spyOn(catalogAppsApi, 'fetchCatalogFacets').mockResolvedValue({
      tags: [{ value: 'tools', label: 'tools', normalizedValue: 'tools', letter: 'T', count: 1 }], publishers: [],
    });
    vi.spyOn(catalogAppsApi, 'fetchApps').mockResolvedValue({
      data: [app], page: 1, pageSize: 20, total: 1,
    });
    const create = vi.spyOn(accountApi, 'createOwnBundle').mockResolvedValue({
      id: 'bundle-id', slug: 'my-bundle', name: 'My bundle', description: '',
      visibility: 'private', appCount: 1, tags: ['tools'], apps: [app],
      updatedAt: '2026-08-08T00:00:00Z', version: 0,
    });
    const { container } = render(
      <MemoryRouter initialEntries={['/dashboard/bundles/new']}>
        <Routes>
          <Route path="/dashboard/bundles/new" element={<BundleEditorPage />} />
          <Route path="/dashboard/bundles/:id/edit" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => expect(catalogAppsApi.fetchApps).toHaveBeenCalledWith(
      expect.objectContaining({ filter: 'available', sort: 'relevance', pageSize: 20, searchMode: 'lexical' }), expect.any(AbortSignal),
    ));
    expect(screen.getByRole('textbox', { name: t('account.bundles.name') })).toBeRequired();
    expect(screen.getByRole('textbox', { name: t('account.bundles.slug') })).toBeInTheDocument();
    const textInputs = container.querySelectorAll('.bundle-fields input');
    fireEvent.change(textInputs[0], { target: { value: 'My bundle' } });
    expect(textInputs[1]).toHaveValue('my-bundle');
    fireEvent.click(screen.getByRole('button', { name: t('bundleTags.choose') }));
    fireEvent.click(await screen.findByRole('checkbox', { name: 'tools' }));
    fireEvent.click(screen.getByRole('button', { name: t('bundleTags.apply') }));
    fireEvent.click(await screen.findByRole('button', { name: 'Añadir Sample App' }));
    fireEvent.click(screen.getByRole('button', { name: t('account.save') }));

    await waitFor(() => expect(create).toHaveBeenCalledWith({
      name: 'My bundle', description: '', slug: 'my-bundle', tags: ['tools'],
      appIds: [app.id],
    }));
    expect(await screen.findByTestId('location')).toHaveTextContent(
      '/dashboard/bundles/bundle-id/edit',
    );
  });

  it('renderiza actividad reciente y un fallo recuperable del dashboard', async () => {
    const dashboard = {
      account: user,
      counts: { bundles: 1, publicBundles: 1, privateBundles: 0, downloads: 2 },
      recentDownloads: [{
        appId: app.id, appName: app.name, iconUrl: 'https://example.com/icon.png',
        jobId: 'job-1', downloadedAt: '2026-08-24T10:00:00Z',
      }, {
        appId: 'app-2', appName: 'Without icon', jobId: 'job-2',
        downloadedAt: '2026-08-24T11:00:00Z',
      }],
      recentBundles: [{
        id: 'bundle-1', slug: 'tools', name: 'Tools', visibility: 'public' as const,
        appCount: 2, tags: [], updatedAt: '2026-08-24T10:00:00Z', version: 1,
      }],
    };
    const fetch = vi.spyOn(accountApi, 'fetchDashboard').mockResolvedValueOnce(dashboard)
      .mockRejectedValueOnce(new TypeError('offline'));
    const first = render(<MemoryRouter><AuthProvider><DashboardPage /></AuthProvider></MemoryRouter>);
    expect(await screen.findByText('Without icon')).toBeInTheDocument();
    expect(first.container.querySelector('img')).toHaveAttribute(
      'src', 'https://example.com/icon.png',
    );
    expect(screen.getByRole('link', { name: 'Tools' })).toHaveAttribute(
      'href', '/dashboard/bundles/bundle-1/edit',
    );
    expect(screen.getByText('2 · Público')).toBeInTheDocument();
    first.unmount();
    render(<MemoryRouter><AuthProvider><DashboardPage /></AuthProvider></MemoryRouter>);
    expect(await screen.findByText(t('account.dashboard.failed'))).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('lista bundles propios y muestra el error de carga', async () => {
    const bundle = {
      id: 'bundle-1', slug: 'tools', name: 'Tools', description: null,
      visibility: 'private' as const, appCount: 1, tags: [],
      updatedAt: '2026-08-24T10:00:00Z', version: 1,
    };
    vi.spyOn(accountApi, 'fetchOwnBundles')
      .mockResolvedValueOnce({ data: [bundle], page: 1, pageSize: 20, total: 1 })
      .mockRejectedValueOnce(new TypeError('offline'));
    const first = render(<MemoryRouter><AuthProvider><AccountBundlesPage /></AuthProvider></MemoryRouter>);
    expect(await screen.findByRole('link', { name: 'Tools' })).toBeInTheDocument();
    expect(screen.getByText('1 · Privado')).toBeInTheDocument();
    first.unmount();
    render(<MemoryRouter><AuthProvider><AccountBundlesPage /></AuthProvider></MemoryRouter>);
    expect(await screen.findByText(t('account.bundles.failed'))).toBeInTheDocument();
  });

  it('edita, deselecciona y elimina un bundle existente con confirmación', async () => {
    const existing = {
      id: 'bundle-1', slug: 'tools', name: 'Tools', description: null,
      visibility: 'private' as const, appCount: 1, tags: ['dev'], apps: [app],
      updatedAt: '2026-08-24T10:00:00Z', version: 3,
    };
    vi.spyOn(accountApi, 'fetchOwnBundle').mockResolvedValue(existing);
    vi.spyOn(catalogAppsApi, 'fetchApps').mockResolvedValue({
      data: [app], page: 1, pageSize: 60, total: 1,
    });
    const update = vi.spyOn(accountApi, 'updateOwnBundle').mockResolvedValue({
      ...existing, visibility: 'public', apps: [], appCount: 0, version: 4,
    });
    const remove = vi.spyOn(accountApi, 'deleteOwnBundle').mockResolvedValue(undefined);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(
      <MemoryRouter initialEntries={['/dashboard/bundles/bundle-1/edit']}>
        <Routes>
          <Route path="/dashboard/bundles/:id/edit" element={<BundleEditorPage />} />
          <Route path="/dashboard/bundles" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByDisplayValue('Tools')).toBeInTheDocument();
    fireEvent.click(await screen.findByRole('button', { name: 'Quitar Sample App' }));
    expect(screen.queryByText(t('account.bundles.publicationNotice'))).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: t('account.bundles.visibility') }), { target: { value: 'public' } });
    expect(screen.getByText(t('account.bundles.publicationNotice'))).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: t('account.bundles.openPublic') })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: t('account.save') }));
    await waitFor(() => expect(update).toHaveBeenCalledWith(
      'bundle-1',
      expect.objectContaining({ visibility: 'public', expectedVersion: 3, appIds: [] }),
    ));
    expect(await screen.findByRole('link', { name: t('account.bundles.openPublic') })).toHaveAttribute('href', '/bundles/bundle-1');
    expect(screen.getByRole('textbox', { name: t('account.bundles.publicLink') })).toHaveValue(`${window.location.origin}/bundles/bundle-1`);

    const deleteButton = screen.getByRole('button', { name: t('account.delete') });
    fireEvent.click(deleteButton);
    expect(remove).not.toHaveBeenCalled();
    fireEvent.click(deleteButton);
    await waitFor(() => expect(remove).toHaveBeenCalledWith('bundle-1'));
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(await screen.findByTestId('location')).toHaveTextContent('/dashboard/bundles');
  });

  it('retira el enlace compartible solo cuando el servidor confirma que el bundle es privado', async () => {
    const existing = { id: 'bundle-1', slug: 'old-slug', name: 'Tools', description: '', visibility: 'public' as const,
      appCount: 0, tags: [], apps: [], version: 3, updatedAt: '2026-11-06T12:00:00Z' };
    vi.spyOn(accountApi, 'fetchOwnBundle').mockResolvedValue(existing);
    vi.spyOn(catalogAppsApi, 'fetchApps').mockResolvedValue({ data: [], page: 1, pageSize: 20, total: 0 });
    const update = vi.spyOn(accountApi, 'updateOwnBundle').mockRejectedValueOnce(new Error('unavailable'))
      .mockResolvedValue({ ...existing, visibility: 'private', version: 4 });
    const { container } = render(<MemoryRouter initialEntries={['/dashboard/bundles/bundle-1/edit']}>
      <Routes><Route path="/dashboard/bundles/:id/edit" element={<BundleEditorPage />} /></Routes>
    </MemoryRouter>);
    const publicLink = await screen.findByRole('link', { name: t('account.bundles.openPublic') });
    expect(publicLink).toHaveAttribute('href', '/bundles/bundle-1');
    fireEvent.change(screen.getByRole('combobox', { name: t('account.bundles.visibility') }), { target: { value: 'private' } });
    expect(publicLink).toBeInTheDocument();
    fireEvent.submit(container.querySelector('form')!);
    expect(await screen.findByRole('alert')).toHaveTextContent(t('account.bundles.saveFailed'));
    expect(publicLink).toBeInTheDocument();
    fireEvent.submit(container.querySelector('form')!);
    await waitFor(() => expect(screen.queryByRole('link', { name: t('account.bundles.openPublic') })).not.toBeInTheDocument());
    expect(update).toHaveBeenLastCalledWith('bundle-1', expect.objectContaining({ expectedVersion: 3, visibility: 'private' }));
  });

  it('actualiza el principal después de cambiar el username', async () => {
    vi.mocked(accountApi.me).mockResolvedValue(user);
    const changed = { ...user, username: 'renamed-person' };
    const update = vi.spyOn(accountApi, 'updateProfile').mockResolvedValue(changed);
    const { container } = render(
      <MemoryRouter><AuthProvider><ProfileAfterAuthentication /></AuthProvider></MemoryRouter>,
    );
    await waitFor(() => expect(container.querySelector('input[autocomplete="username"]')).not.toBeNull());
    const input = container.querySelector('input[autocomplete="username"]')!;
    fireEvent.change(input, { target: { value: 'renamed-person' } });
    fireEvent.submit(container.querySelector('form')!);
    await waitFor(() => expect(update).toHaveBeenCalledWith('renamed-person'));
    expect(await screen.findByText(t('account.profile.saved'))).toBeInTheDocument();
  });

  it('exige confirmación al borrar bundles y distingue los resultados vacíos', async () => {
    const remove = vi.spyOn(accountApi, 'deleteOwnBundles')
      .mockResolvedValueOnce({ deleted: 2 })
      .mockResolvedValueOnce({ deleted: 0 });
    renderProfile();

    fireEvent.click(await screen.findByRole('button', { name: t('account.profile.deletePublicBundles') }));
    expect(screen.getByText(t('account.profile.publicBundlesConfirm'))).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: t('common.cancel') }));
    expect(remove).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: t('account.profile.deletePublicBundles') }));
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith('public'));
    expect(await screen.findByText(t('account.profile.publicBundlesDeleted'))).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: t('account.profile.deletePrivateBundles') }));
    expect(screen.getByText(t('account.profile.privateBundlesConfirm'))).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith('private'));
    expect(await screen.findByText(t('account.profile.privateBundlesEmpty'))).toBeInTheDocument();
  });

  it('solicita la baja de cuenta y vuelve al inicio de sesión tras confirmarla', async () => {
    const request = vi.spyOn(accountApi, 'deleteOwnAccount').mockResolvedValue(undefined);
    renderProfile();

    fireEvent.click(await screen.findByRole('button', { name: t('account.profile.deleteAccount') }));
    expect(screen.getByText(t('account.profile.deleteAccountConfirm'))).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    expect(await screen.findByText(t('account.profile.accountDeletionRequested'))).toBeInTheDocument();
    expect(request).toHaveBeenCalledOnce();

    fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }));
    expect(screen.getByText(t('account.profile.accountDeletionRequested'))).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.continueToLogin') }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(accountApi.logout).toHaveBeenCalledOnce();
  });

  it('permite reintentar las eliminaciones cuando la API falla', async () => {
    const remove = vi.spyOn(accountApi, 'deleteOwnBundles')
      .mockRejectedValueOnce(new TypeError('offline'))
      .mockResolvedValueOnce({ deleted: 1 });
    const request = vi.spyOn(accountApi, 'deleteOwnAccount')
      .mockRejectedValueOnce(new TypeError('offline'))
      .mockResolvedValueOnce(undefined);
    renderProfile();

    fireEvent.click(await screen.findByRole('button', { name: t('account.profile.deletePrivateBundles') }));
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    expect(await screen.findByText(t('account.profile.deleteBundlesFailed'))).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.deletePrivateBundles') }));
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    expect(await screen.findByText(t('account.profile.privateBundlesDeleted'))).toBeInTheDocument();
    expect(remove).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole('button', { name: t('account.profile.deleteAccount') }));
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    expect(await screen.findByText(t('account.profile.deleteAccountFailed'))).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.deleteAccount') }));
    fireEvent.click(screen.getByRole('button', { name: t('account.profile.confirmDelete') }));
    expect(await screen.findByText(t('account.profile.accountDeletionRequested'))).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(2);
  });

  it('cierra sesión desde el layout de cuenta', async () => {
    vi.mocked(accountApi.me).mockResolvedValue(user);
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <AuthProvider>
          <Routes>
            <Route path="/dashboard" element={<AccountLayout />}>
              <Route index element={<p>Contenido</p>} />
            </Route>
            <Route path="/login" element={<LocationProbe />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getByRole('button', { name: t('nav.logout') })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: t('nav.logout') }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(accountApi.logout).toHaveBeenCalledOnce();
  });

  it('conserva la cuenta y permite reintentar cuando falla el cierre de sesión', async () => {
    vi.mocked(accountApi.me).mockResolvedValue(user);
    vi.mocked(accountApi.logout).mockRejectedValueOnce(new TypeError('offline'));
    render(<MemoryRouter initialEntries={['/dashboard']}><AuthProvider><Routes>
      <Route path="/dashboard" element={<AccountLayout />}><Route index element={<p>Contenido privado</p>} /></Route>
      <Route path="/login" element={<LocationProbe />} />
    </Routes></AuthProvider></MemoryRouter>);
    const button = await screen.findByRole('button', { name: t('nav.logout') });
    fireEvent.click(button);
    expect(await screen.findByRole('alert')).toHaveTextContent(t('account.logout.failed'));
    expect(screen.getByText('Contenido privado')).toBeInTheDocument();
    expect(screen.queryByTestId('location')).toBeNull();
    fireEvent.click(button);
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
  });
});
