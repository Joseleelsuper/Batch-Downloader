import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { createServer } from 'vite';

const app = {
  id: 'app-1', slug: 'example-app', packageId: 'Example.App', name: 'Aplicación de ejemplo',
  publisher: 'Example', tags: [], operatingSystems: ['windows', 'linux'], sourceLabel: 'Oficial',
  resolutionStatus: 'direct', validationStatus: 'valid', downloadable: true,
  updatedAt: '2026-10-01T00:00:00Z',
};
const ownBundleId = '00000000-0000-0000-0000-000000000002';
const bundle = {
  id: '00000000-0000-0000-0000-000000000001', slug: 'example-bundle', name: 'Bundle de ejemplo', description: 'Aplicaciones de ejemplo',
  creatorUsername: 'person', type: 'official', visibility: 'public', starCount: 0,
  appCount: 1, tags: [], operatingSystems: ['windows', 'linux'], previewApps: [app], apps: [app],
  platformAvailability: [
    { operatingSystem: 'windows', downloadableAppCount: 1, previewApps: [app] },
    { operatingSystem: 'linux', downloadableAppCount: 1, previewApps: [app] },
  ],
  updatedAt: '2026-10-01T00:00:00Z',
};
const user = {
  id: 'user-1', username: 'person', email: 'person@example.com', emailVerified: true,
  role: 'USER', createdAt: '2026-10-01T00:00:00Z',
};
const job = {
  id: 'job-1', status: 'QUEUED', failureCode: null, progress: 0,
  requestedCount: 1, acceptedCount: 1, omittedCount: 0, items: [],
  createdAt: '2026-10-01T00:00:00Z', expiresAt: '2026-10-02T00:00:00Z',
};

async function tabTo(page, target) {
  for (let index = 0; index < 80; index += 1) {
    if (await target.evaluate((element) => element === document.activeElement)) return;
    await page.keyboard.press('Tab');
  }
  throw new Error(`Keyboard could not reach ${target.toString()}`);
}

async function mockApi(page, state) {
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    let body;
    let status = 200;
    if (path === '/api/v1/auth/me') body = state.authenticated ? { ...user, role: state.role } : null;
    else if (path === '/api/v1/auth/csrf') body = { token: 'keyboard-test' };
    else if (path === '/api/v1/auth/magic-link/request') status = 204;
    else if (path.startsWith('/api/v1/locales/')) status = 404;
    else if (path === '/api/v1/apps/stats') body = {
      total: 1, filters: { all: 1, available: 1, review: 0, missing: 0 },
      generatedAt: '2026-10-01T00:00:00Z',
    };
    else if (path === '/api/v1/apps/facets') body = { tags: [], publishers: [] };
    else if (path === '/api/v1/apps/app-1') body = { ...app, notes: '', officialUrl: 'https://publisher.example/',
      resolutionStatus: state.inspectResolverView ? 'requires_manual_review' : 'direct', downloadable: !state.inspectResolverView,
      operatingSystems: state.inspectResolverView ? ['windows'] : app.operatingSystems,
      downloadOptions: [{ id: 'source-1', filename: 'example.exe', operatingSystem: 'windows',
        architecture: 'x86_64', version: '1.0', isLatest: true, isPrimary: true, sourceLabel: 'Oficial',
        score: 100, finalDomain: 'cdn.example.test', sizeBytes: 1048576, checkedAt: '2026-11-06T12:00:00Z' }] };
    else if (path === '/api/v1/apps') body = {
      data: [app], page: Number(url.searchParams.get('page') ?? 1), pageSize: 12, total: state.appTotal ?? 1,
    };
    else if (path === `/api/v1/bundles/${bundle.id}`) body = { ...bundle,
      inactiveAppCount: state.role === 'ADMIN' ? state.inactiveBundleApps : 0 };
    else if (path === '/api/v1/bundles') body = {
      data: url.searchParams.get('type') === 'official' && !state.bundleDeleted ? [bundle] : [],
      page: 1, pageSize: 3, total: url.searchParams.get('type') === 'official' && !state.bundleDeleted ? 1 : 0,
    };
    else if (path === '/api/v1/download-jobs/linux-preview') body = {
      target: 'apt', architecture: 'x86_64', totalCount: 1,
      automaticCount: 1, manualCount: 0, omittedCount: 0, items: [],
    };
    else if (path === '/api/v1/download-jobs' && request.method() === 'POST') {
      state.createdJobs += 1;
      body = job;
    }
    else if (path === '/api/v1/download-jobs/job-1') body = job;
    else if (path === '/api/v1/download-jobs/job-1/activity') status = 204;
    else if (path === '/api/v1/download-jobs/job-1/events') {
      await route.fulfill({ status: 200, contentType: 'text/event-stream', body: '' });
      return;
    } else if (path === '/api/v1/users/me/software-requests' && request.method() === 'POST') {
      state.softwareRequests.push({ ...request.postDataJSON(), id: 'request-1', status: 'pending',
        reviewNote: '', version: 0, createdAt: '2026-11-05T12:00:00Z', reviewedAt: null });
      body = state.softwareRequests.at(-1);
      status = 201;
    } else if (path === '/api/v1/users/me/software-requests' || path === '/api/v1/admin/software-requests') {
      const data = state.softwareRequests.filter((item) => !url.searchParams.has('status') || item.status === url.searchParams.get('status'));
      body = { data, page: 1, pageSize: 12, total: data.length };
    } else if (path === '/api/v1/admin/software-requests/request-1' && request.method() === 'PATCH') {
      Object.assign(state.softwareRequests[0], request.postDataJSON());
      state.softwareRequests[0].version += 1;
      body = state.softwareRequests[0];
    } else if (path === `/api/v1/admin/bundles/${bundle.id}` && request.method() === 'PATCH') {
      state.bundleSaves += 1;
      state.inactiveBundleApps = 0;
      body = { ...bundle, inactiveAppCount: 0 };
    } else if (path === `/api/v1/admin/bundles/${bundle.id}` && request.method() === 'DELETE') {
      state.bundleDeleted = true;
      status = 204;
    } else if (path === '/api/v1/admin/bundles/custom-tags') body = [];
    else if (path === '/api/v1/admin/apps') body = { data: state.inspectResolverView ? [app] : [],
      page: 1, pageSize: 20, total: state.inspectResolverView ? 1 : 0 };
    else if (path === '/api/v1/admin/apps/absence-verifications/summary') body = { active: 1, missing: 0, missingWithoutActiveEvidence: 0, review: 1 };
    else if (path === '/api/v1/admin/apps/app-1/manual-installer-inspections/current') body = {
      id: 'inspection-1', appId: app.id, status: 'ready', phase: 'ready', expectedAppVersion: 0,
      warnings: [], installers: [{ finalDomain: 'cdn.example.test', filename: 'example.exe', extension: '.exe',
        contentType: 'application/octet-stream', sizeBytes: 1024, operatingSystem: 'windows',
        architecture: 'x86_64', platformRequired: false, redirects: [
          { domain: 'publisher.example', status: 302 }, { domain: 'mirror.example', status: 307 },
        ] }], createdAt: '2026-11-06T12:00:00Z', updatedAt: '2026-11-06T12:00:00Z', expiresAt: '2026-11-07T12:00:00Z',
    };
    else if (path === '/api/v1/users/me/bundles/custom-tags') body = [];
    else if (path === '/api/v1/users/me/bundles' && request.method() === 'POST') body = {
      id: ownBundleId, slug: 'my-bundle', name: 'My bundle', description: '',
      visibility: 'private', appCount: 1, tags: [], apps: [app], version: 0,
      updatedAt: '2026-10-01T00:00:00Z',
    };
    else if (path === '/api/v1/users/me/bundles') body = { data: [], page: 1, pageSize: 20, total: 0 };
    else if (path === `/api/v1/users/me/bundles/${ownBundleId}`) body = {
      id: ownBundleId, slug: 'my-bundle', name: 'My bundle', description: '',
      visibility: 'private', appCount: 1, tags: [], apps: [app], version: 0,
      updatedAt: '2026-10-01T00:00:00Z',
    };
    else if (path === '/api/v1/seo/metadata') status = 500;
    else status = 404;
    await route.fulfill({ status, contentType: 'application/json', body: status === 204 ? '' : JSON.stringify(body ?? {}) });
  });
}

async function runViewport(browser, baseUrl, viewport) {
  const barriers = [];
  const context = await browser.newContext({ locale: 'es-ES', viewport });
  await context.addInitScript(() => {
    Object.defineProperty(window, 'showSaveFilePicker', { configurable: true, value: undefined });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10_000);
  const state = { authenticated: false, createdJobs: 0, role: 'USER', softwareRequests: [],
    inactiveBundleApps: 2, bundleSaves: 0, bundleDeleted: false, inspectResolverView: false, appTotal: 24 };
  await mockApi(page, state);
  try {
    await page.goto(baseUrl);
    const catalogLink = page.getByRole('link', { name: 'Abrir catálogo' });
    await tabTo(page, catalogLink);
    assert.notEqual(await catalogLink.evaluate((element) => getComputedStyle(element).outlineStyle), 'none');
    await page.keyboard.press('Enter');
    await page.waitForURL('**/catalog');
    process.stdout.write(`Catalog opened at ${viewport.width}px.\n`);

    const sort = page.getByRole('button', { name: 'Cambiar orden' });
    const searchBox = page.getByRole('textbox', { name: 'Buscar aplicaciones' });
    await sort.focus();
    await page.keyboard.press('ArrowDown');
    await page.locator('.sort-option:first-child:focus').waitFor();
    await page.keyboard.press('End');
    await page.locator('.sort-option:last-child:focus').waitFor();
    await page.keyboard.press('Escape');
    await page.getByRole('listbox').waitFor({ state: 'hidden' });
    assert.equal(await sort.evaluate((element) => element === document.activeElement), true);
    await sort.click();
    await page.getByRole('listbox').waitFor();
    await searchBox.click();
    await page.getByRole('listbox').waitFor({ state: 'hidden' });

    const menu = page.getByRole('button', { name: 'Abrir menú' });
    if (viewport.width < 1024) await menu.click();
    const language = page.getByRole('button', { name: 'Seleccionar idioma: ES' });
    await language.focus();
    await page.keyboard.press('ArrowUp');
    await page.locator('.language-option:last-child:focus').waitFor();
    await page.keyboard.press('Escape');
    await page.getByRole('listbox').waitFor({ state: 'hidden' });
    assert.equal(await language.evaluate((element) => element === document.activeElement), true);
    if (viewport.width < 1024) {
      assert.equal(await page.locator('dialog#public-navigation').isVisible(), true);
      await page.keyboard.press('Escape');
      await page.locator('dialog#public-navigation').waitFor({ state: 'hidden' });
    }

    await page.getByRole('textbox', { name: 'Página', exact: true }).fill('2');
    await page.keyboard.press('Enter');
    await page.waitForURL((url) => url.searchParams.get('page') === '2');
    await page.goBack();
    await page.waitForURL((url) => !url.searchParams.has('page'));

    if (viewport.width < 700) {
      const filters = page.getByRole('button', { name: 'Filtros', exact: true });
      await tabTo(page, filters);
      await page.keyboard.press('Enter');
      await page.getByRole('dialog', { name: 'Filtros' }).waitFor();
      const all = page.getByRole('dialog', { name: 'Filtros' }).getByRole('button', { name: /Todas/ });
      await tabTo(page, all);
      await page.keyboard.press('Enter');
      await page.waitForFunction(() => document.querySelector('.filter-item[aria-pressed="true"]')?.textContent?.includes('Todas'));
      await page.keyboard.press('Escape');
      assert.equal(await filters.evaluate((element) => element === document.activeElement), true);
    } else {
      const all = page.getByRole('button', { name: /Todas/ });
      await tabTo(page, all);
      await page.keyboard.press('Enter');
      await page.waitForFunction(() => document.querySelector('.filter-item[aria-pressed="true"]')?.textContent?.includes('Todas'));
    }

    const search = page.getByRole('textbox', { name: 'Buscar aplicaciones' });
    await tabTo(page, search);
    await page.keyboard.type('Ejemplo');
    const selection = page.getByRole('checkbox', { name: 'Seleccionar Aplicación de ejemplo' });
    await tabTo(page, selection);
    await page.keyboard.press('Space');
    assert.equal(await selection.isChecked(), true);
    const details = page.getByRole('button', { name: 'Mostrar detalles de Aplicación de ejemplo' });
    await tabTo(page, details);
    await page.keyboard.press('Enter');
    const closeDetails = page.getByRole('button', { name: 'Ocultar detalles de Aplicación de ejemplo' });
    assert.equal(await closeDetails.getAttribute('aria-expanded'), 'true');
    assert.equal(await closeDetails.evaluate((element) => element === document.activeElement), true);
    await page.getByText('Dominio de descarga', { exact: true }).waitFor();
    assert.equal(await page.getByText('cdn.example.test', { exact: true }).isVisible(), true);
    assert.equal(await page.getByText('1 MiB', { exact: true }).isVisible(), true);
    assert.equal(await page.getByText('Última comprobación de la fuente', { exact: true }).isVisible(), true);
    if (process.env.E2E_SCREENSHOT_DIR) {
      await page.getByText('1 MiB', { exact: true }).scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${process.env.E2E_SCREENSHOT_DIR}/source-evidence-${viewport.width}.png`, animations: 'disabled', fullPage: true });
    }
    await page.keyboard.press('Enter');
    assert.equal(await details.getAttribute('aria-expanded'), 'false');
    const download = page.getByRole('button', { name: 'Descargar ZIP' });
    await tabTo(page, download);
    await page.keyboard.press('Enter');
    await page.getByRole('region', { name: 'Trabajos de descarga' }).waitFor();
    await page.getByRole('progressbar', { name: 'Preparación del ZIP' }).waitFor();
    assert.equal(state.createdJobs, 1);

    await page.goto(`${baseUrl}/bundles/${bundle.id}`);
    const linux = page.getByRole('button', { name: 'Linux: 1 aplicación disponible' });
    await tabTo(page, linux);
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Linux: 1 aplicación disponible', pressed: true }).waitFor();
    assert.equal(new URL(page.url()).searchParams.get('os'), 'linux');
    const bundleDownload = page.getByRole('button', { name: 'Descargar bundle (1)' });
    await tabTo(page, bundleDownload);
    await page.keyboard.press('Enter');
    await page.getByRole('dialog', { name: 'Prepara tu instalación de Linux' }).waitFor();
    await page.keyboard.press('Escape');
    await page.getByRole('dialog', { name: 'Prepara tu instalación de Linux' }).waitFor({ state: 'hidden' });
    const bundleDownloadHandle = await bundleDownload.elementHandle();
    await page.waitForFunction((element) => document.activeElement === element, bundleDownloadHandle);
    if (!await bundleDownload.evaluate((element) => element === document.activeElement)) {
      const focusedTag = await page.evaluate(() => document.activeElement?.tagName ?? 'none');
      barriers.push(`${viewport.width}px: focus moved to ${focusedTag} instead of the bundle download button after Escape`);
    }
    await page.keyboard.press('Enter');
    const linuxDialog = page.getByRole('dialog', { name: 'Prepara tu instalación de Linux' });
    await linuxDialog.waitFor();
    const cancelLinux = linuxDialog.getByRole('button', { name: 'Cancelar' });
    await tabTo(page, cancelLinux);
    await page.keyboard.press('Enter');
    await linuxDialog.waitFor({ state: 'hidden' });
    await page.waitForFunction((element) => document.activeElement === element, bundleDownloadHandle);
    assert.equal(await bundleDownload.evaluate((element) => element === document.activeElement), true);
    assert.equal(await bundleDownload.getAttribute('title'), null);
    const windows = page.getByRole('button', { name: 'Windows: 1 aplicación disponible' });
    await tabTo(page, windows);
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Windows: 1 aplicación disponible', pressed: true }).waitFor();
    assert.equal(new URL(page.url()).searchParams.get('os'), 'windows');
    await tabTo(page, bundleDownload);
    await page.keyboard.press('Enter');
    await page.getByRole('region', { name: 'Trabajos de descarga' }).waitFor();

    await page.goto(`${baseUrl}/login`);
    const email = page.getByRole('textbox', { name: 'Correo electrónico' });
    await tabTo(page, email);
    await page.keyboard.press('Enter');
    const emailError = page.getByRole('alert', { name: '' });
    await emailError.getByText('Introduce una dirección de correo válida.').waitFor();
    assert.equal(await email.getAttribute('aria-describedby'), await emailError.getAttribute('id'));
    assert.equal(await email.getAttribute('aria-invalid'), 'true');
    await page.keyboard.type('person@example.com');
    await emailError.waitFor({ state: 'hidden' });
    assert.equal(await email.getAttribute('aria-invalid'), null);
    await page.keyboard.press('Enter');
    await page.getByRole('status').getByText('Revisa tu bandeja de entrada').waitFor();

    await page.goto(`${baseUrl}/login#token=keyboard-test`);
    await page.getByRole('button', { name: 'Iniciar sesión con este enlace' }).waitFor();
    assert.equal(new URL(page.url()).hash, '');

    state.authenticated = true;
    await page.goto(`${baseUrl}/dashboard/bundles/new`);
    const name = page.getByRole('textbox', { name: 'Nombre' });
    await tabTo(page, name);
    await page.keyboard.type('My bundle');
    const add = page.getByRole('button', { name: 'Añadir Aplicación de ejemplo' });
    await tabTo(page, add);
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Quitar Aplicación de ejemplo' }).waitFor();
    const tags = page.getByRole('button', { name: 'Elegir etiquetas' });
    await tabTo(page, tags);
    await page.keyboard.press('Enter');
    const tagDialog = page.getByRole('dialog', { name: 'Etiquetas y editores' });
    await tagDialog.waitFor();
    await page.keyboard.press('Escape');
    await tagDialog.waitFor({ state: 'hidden' });
    assert.equal(await tags.evaluate((element) => element === document.activeElement), true);
    const save = page.getByRole('button', { name: 'Guardar' });
    await tabTo(page, save);
    await page.keyboard.press('Enter');
    await page.waitForURL(`**/dashboard/bundles/${ownBundleId}/edit`);

    await page.goto(`${baseUrl}/dashboard/software-requests`);
    await tabTo(page, page.getByRole('textbox', { name: 'Nombre de la aplicación' }));
    await page.keyboard.type('Editor solicitado');
    await tabTo(page, page.getByRole('textbox', { name: 'Página oficial HTTPS' }));
    await page.keyboard.type('https://example.org/');
    await tabTo(page, page.getByRole('button', { name: 'Enviar solicitud' }));
    await page.keyboard.press('Enter');
    await page.getByRole('heading', { name: 'Editor solicitado' }).waitFor();
    assert.equal(state.softwareRequests.length, 1);
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: `${process.env.E2E_SCREENSHOT_DIR}/software-user-${viewport.width}.png` });

    state.role = 'ADMIN';
    await page.goto(`${baseUrl}/admin/software-requests`);
    const decision = page.getByRole('combobox', { name: 'Decisión' });
    await tabTo(page, decision);
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Tab');
    const reason = page.getByRole('textbox', { name: 'Motivo de la revisión' });
    await tabTo(page, reason);
    await page.keyboard.type('No se ha localizado un instalador compatible.');
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: `${process.env.E2E_SCREENSHOT_DIR}/software-admin-${viewport.width}.png` });
    await tabTo(page, page.getByRole('button', { name: 'Guardar revisión' }));
    await page.keyboard.press('Enter');
    await page.getByRole('heading', { name: 'Editor solicitado' }).waitFor({ state: 'hidden' });
    assert.equal(state.softwareRequests[0].status, 'rejected');
    assert.equal(state.softwareRequests[0].version, 1);
    await page.goto(`${baseUrl}/admin/bundles`);
    await tabTo(page, page.getByRole('button', { name: /Bundle de ejemplo/ }));
    await page.keyboard.press('Enter');
    const inactiveWarning = page.getByRole('alert').filter({ hasText: '2 aplicaciones inactivas' });
    await inactiveWarning.waitFor();
    const saveOfficial = page.getByRole('button', { name: 'Guardar cambios' });
    assert.equal(await saveOfficial.isDisabled(), true);
    const acknowledge = page.getByRole('checkbox', { name: /Confirmo que al guardar/ });
    await tabTo(page, acknowledge);
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: `${process.env.E2E_SCREENSHOT_DIR}/bundle-maintenance-${viewport.width}.png` });
    await page.keyboard.press('Space');
    await tabTo(page, saveOfficial);
    await page.keyboard.press('Enter');
    await inactiveWarning.waitFor({ state: 'hidden' });
    assert.equal(state.bundleSaves, 1);
    const deleteOfficial = page.getByRole('button', { name: 'Eliminar bundle', exact: true });
    await tabTo(page, deleteOfficial);
    page.once('dialog', (dialog) => dialog.dismiss());
    await page.keyboard.press('Enter');
    assert.equal(state.bundleDeleted, false);
    page.once('dialog', (dialog) => dialog.accept());
    await page.keyboard.press('Enter');
    await page.getByText('Bundle eliminado.', { exact: true }).waitFor();
    assert.equal(state.bundleDeleted, true);
    state.inspectResolverView = true;
    await page.goto(`${baseUrl}/admin/apps`);
    await tabTo(page, page.getByRole('option', { name: /Aplicación de ejemplo/ }));
    await page.keyboard.press('Enter');
    const trace = page.getByText('publisher.example (HTTP 302) → mirror.example (HTTP 307) → cdn.example.test', { exact: true });
    await trace.waitFor();
    await trace.scrollIntoViewIfNeeded();
    assert.equal(await trace.evaluate((element) => element.scrollWidth <= element.clientWidth + 1), true);
    assert.notEqual(await trace.evaluate((element) => getComputedStyle(element).whiteSpace), 'nowrap');
    if (process.env.E2E_SCREENSHOT_DIR) await page.locator('.installer-evidence').screenshot({ path: `${process.env.E2E_SCREENSHOT_DIR}/resolver-evidence-${viewport.width}.png`, animations: 'disabled' });
    state.role = 'USER';
    await page.goto(`${baseUrl}/dashboard/software-requests`);
    await page.getByText('No se ha localizado un instalador compatible.', { exact: true }).waitFor();
    await page.getByText('Rechazada', { exact: false }).waitFor();
    process.stdout.write(`Keyboard flows completed at ${viewport.width}×${viewport.height}.\n`);
    return barriers;
  } finally {
    await context.close();
  }
}

const server = await createServer({ server: { host: '127.0.0.1', port: 0 } });
let browser;
try {
  await server.listen();
  const baseUrl = server.resolvedUrls.local[0].replace(/\/$/, '');
  browser = await chromium.launch({ headless: true });
  process.stdout.write(`Chromium ${browser.version()}.\n`);
  const barriers = [
    ...await runViewport(browser, baseUrl, { width: 1280, height: 800 }),
    ...await runViewport(browser, baseUrl, { width: 390, height: 844 }),
  ];
  if (barriers.length) throw new Error(`Keyboard barriers found:\n${barriers.join('\n')}`);
} finally {
  await browser?.close();
  await server.close();
}
