import { CatalogEntry } from './pages/catalog/CatalogEntry';
import { AccountLayout } from './pages/account/AccountLayout';
import { RouteContent } from './routing/ContentBoundary';
import {
  BookOpenText,
  BrainCircuit,
  Boxes,
  FileText,
  Globe2,
  Github,
  Home,
  ListFilter,
  LogOut,
  PackagePlus,
  Play,
  Shield,
  UserCircle,
} from 'lucide-react';
import { useState, type JSX } from 'react';
import { Link, NavLink, Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom';
import { DownloadJobsProvider } from './downloads/DownloadJobsContext';
import { GlobalDownloadJobOverlay } from './downloads/GlobalDownloadJobOverlay';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { useTranslation } from './services/i18n';
import { lazyNamed } from './routing/lazyNamed';
import { PageMetadata } from './components/PageMetadata';
import { LanguageSelector } from './components/LanguageSelector';
import { MobileAppHeader, MobileMenuButton, ResponsivePanel } from './components/ResponsivePanel';
import { HomePage } from './pages/public/HomePage';
import type { AuthUser } from './types/catalog';

const AdminAppsWorkbenchPage = lazyNamed(
  () => import('./pages/admin/AdminAppsPage'),
  'AdminAppsPage',
);
const SemanticAiPage = lazyNamed(
  () => import('./pages/admin/SemanticAiPage'),
  'SemanticAiPage',
);
const AdminScraperPage = lazyNamed(
  () => import('./pages/admin/AdminScraperPage'),
  'AdminScraperPage',
);
const AccountBundlesPage = lazyNamed(
  () => import('./pages/account/AccountBundlesPage'),
  'AccountBundlesPage',
);
const AdminLoginPage = lazyNamed(
  () => import('./pages/account/AdminLoginPage'),
  'AdminLoginPage',
);
const BundleEditorPage = lazyNamed(
  () => import('./pages/account/BundleEditorPage'),
  'BundleEditorPage',
);
const DashboardPage = lazyNamed(
  () => import('./pages/account/DashboardPage'),
  'DashboardPage',
);
const ProfilePage = lazyNamed(
  () => import('./pages/account/ProfilePage'),
  'ProfilePage',
);
const UserLoginPage = lazyNamed(
  () => import('./pages/account/UserLoginPage'),
  'UserLoginPage',
);

const AdminDashboard = lazyNamed(() => import('./pages/admin/AdminDashboard'), 'AdminDashboard');
const AdminAuditPage = lazyNamed(() => import('./pages/admin/AdminAuditPage'), 'AdminAuditPage');
const AdminBundlesPage = lazyNamed(() => import('./pages/admin/AdminBundlesPage'), 'AdminBundlesPage');
const BundleCatalogPage = lazyNamed(() => import('./pages/catalog/BundleCatalogPage'), 'BundleCatalogPage');
const BundleFacetDirectoryPage = lazyNamed(() => import('./pages/catalog/BundleFacetDirectoryPage'), 'BundleFacetDirectoryPage');
const FacetDirectoryPage = lazyNamed(() => import('./pages/catalog/FacetDirectoryPage'), 'FacetDirectoryPage');
const BundleDetailPage = lazyNamed(() => import('./pages/public/BundleDetailPage'), 'BundleDetailPage');
const BundleDraftPage = lazyNamed(() => import('./pages/public/BundleDraftPage'), 'BundleDraftPage');
const SoftwareRequestsPage = lazyNamed(() => import('./pages/SoftwareRequestsPage'), 'SoftwareRequestsPage');

export default function App() {
  return <AuthProvider><AppRoutes /></AuthProvider>;
}

function AppRoutes() {
  const { account: auth, status, signOut } = useAuth();
  const checkingAuth = status === 'checking';
  const onLogout = () => { void signOut(); };

  return (
    <DownloadJobsProvider accountScope={checkingAuth ? null : auth?.id ?? 'anonymous'}>
      <PageMetadata />
        <Routes>
        <Route element={<PublicLayout auth={auth} onLogout={onLogout} />}>
          <Route index element={<HomePage />} />
          <Route path="catalog" element={<CatalogEntry />} />
          <Route path="catalog/bundles" element={<BundleCatalogPage />} />
          <Route path="catalog/bundles/tags" element={<BundleFacetDirectoryPage kind="tags" />} />
          <Route path="catalog/bundles/creators" element={<BundleFacetDirectoryPage kind="creators" />} />
          <Route path="catalog/app/:appId" element={<CatalogEntry />} />
          <Route path="catalog/tags" element={<FacetDirectoryPage kind="tags" />} />
          <Route path="catalog/editors" element={<FacetDirectoryPage kind="publishers" />} />
          <Route path="bundles/:id" element={<BundleRoute><BundleDetailPage /></BundleRoute>} />
          <Route path="bundles/:id/customize" element={<BundleRoute><BundleDraftPage /></BundleRoute>} />
          <Route path="login" element={<UserLoginPage />} />
          <Route path="error" element={<PublicErrorPage />} />
          <Route path="terms" element={<LegalPage kind="terms" />} />
          <Route path="privacy" element={<LegalPage kind="privacy" />} />
          <Route path="admin/login" element={<AdminLoginPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
        <Route
          element={
            <RequireAccount auth={auth} checking={checkingAuth}>
              <AccountLayout />
            </RequireAccount>
          }
        >
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="dashboard/bundles" element={<AccountBundlesPage />} />
          <Route path="dashboard/bundles/new" element={<BundleEditorPage />} />
          <Route path="dashboard/bundles/:id/edit" element={<BundleRoute><BundleEditorPage /></BundleRoute>} />
          <Route path="dashboard/software-requests" element={<SoftwareRequestsPage />} />
          <Route path="profile" element={<ProfilePage />} />
        </Route>
        <Route
          path="admin"
          element={
            <RequireAdmin auth={auth} checking={checkingAuth}>
              <AdminLayout onLogout={onLogout} />
            </RequireAdmin>
          }
        >
          <Route index element={<AdminDashboard />} />
          <Route path="apps" element={<AdminAppsWorkbenchPage />} />
          <Route path="bundles" element={<AdminBundlesPage />} />
          <Route path="scraper" element={<AdminScraperPage />} />
          <Route path="semantic" element={<SemanticAiPage />} />
          <Route path="semantic/:semanticSection" element={<SemanticAiPage />} />
          <Route path="audit" element={<AdminAuditPage />} />
          <Route path="software-requests" element={<SoftwareRequestsPage admin />} />
        </Route>
        </Routes>
      <GlobalDownloadJobOverlay />
    </DownloadJobsProvider>
  );
}

function PublicLayout({ auth, onLogout }: { auth: AuthUser | null; onLogout: () => void }) {
  const location = useLocation();
  const lockedCatalogSurface = location.pathname === '/catalog' || location.pathname === '/catalog/bundles'
    || location.pathname.startsWith('/catalog/app/');

  return (
    <div className={`site-shell ${lockedCatalogSurface ? 'site-shell-app' : ''}`}>
      <Topbar auth={auth} onLogout={onLogout} />
      <RouteContent />
      <Footer />
    </div>
  );
}

function Topbar({ auth, onLogout }: { auth: AuthUser | null; onLogout: () => void }) {
  const currentPath = useLocation().pathname;
  const t = useTranslation();
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <header className="topbar">
      <Link className="brand" to="/">
        <img className="brand-icon" src="/assets/icon.ico" alt="" aria-hidden="true" />
        <span className="brand-title">{t('app.title')}</span>
      </Link>
      <MobileMenuButton controls="public-navigation" open={menuOpen} onClick={() => setMenuOpen(true)} />
      <ResponsivePanel id="public-navigation" title={t('nav.main')} open={menuOpen}
        onClose={() => setMenuOpen(false)} desktopClassName="topbar-navigation">
      <nav className="main-nav" aria-label={t('nav.main')}>
        <NavLink to="/">{t('nav.home')}</NavLink>
        <NavLink to="/catalog" end={currentPath.startsWith('/catalog/bundles')}>{t('nav.catalog')}</NavLink>
        <NavLink to="/catalog/bundles">{t('bundle.catalog.title')}</NavLink>
      </nav>
      <div className="topbar-actions">
        <LanguageSelector />
        {auth?.role === 'ADMIN' ? (
          <>
            <NavLink className="admin-link" to="/admin">
              <Shield size={18} />
              {t('nav.admin')}
            </NavLink>
            <button type="button" onClick={onLogout}>
              <LogOut size={18} />
              {t('nav.logout')}
            </button>
          </>
        ) : auth?.role === 'USER' ? (
          <>
            <NavLink className="admin-link" to="/dashboard">
              <UserCircle size={22} />
              {auth.username}
            </NavLink>
            <button type="button" onClick={onLogout}><LogOut size={18} />{t('nav.logout')}</button>
          </>
        ) : (
          <NavLink className="admin-link" to="/login">
            <UserCircle size={22} />
            {t('nav.login')}
          </NavLink>
        )}
      </div>
      </ResponsivePanel>
    </header>
  );
}

function Footer() {
  const t = useTranslation();
  return (
    <footer className="site-footer">
      <div className="site-footer-grid">
        <nav className="site-footer-column" aria-labelledby="footer-pages-title">
          <h2 id="footer-pages-title">{t('footer.pages')}</h2>
          <Link to="/"><Home aria-hidden="true" /><span>{t('nav.home')}</span></Link>
          <Link to="/catalog"><Boxes aria-hidden="true" /><span>{t('nav.catalog')}</span></Link>
          <Link to="/login"><UserCircle aria-hidden="true" /><span>{t('footer.login')}</span></Link>
        </nav>
        <nav className="site-footer-column" aria-labelledby="footer-legal-title">
          <h2 id="footer-legal-title">{t('footer.legal')}</h2>
          <Link to="/terms"><FileText aria-hidden="true" /><span>{t('footer.terms')}</span></Link>
          <Link to="/privacy"><Shield aria-hidden="true" /><span>{t('footer.privacy')}</span></Link>
        </nav>
        <section className="site-footer-column" aria-labelledby="footer-project-title">
          <h2 id="footer-project-title">{t('footer.project')}</h2>
          <a href="https://joseleelportfolio.vercel.app/" target="_blank" rel="noreferrer">
            <Globe2 aria-hidden="true" />
            <span>{t('footer.portfolio')}</span>
          </a>
          <a href="https://github.com/Joseleelsuper/Batch-Downloader" target="_blank" rel="noreferrer">
            <Github aria-hidden="true" />
            <span>{t('footer.github')}</span>
          </a>
          <a href="https://github.com/Joseleelsuper/Batch-Downloader-Memoria/releases/latest" target="_blank" rel="noreferrer">
            <BookOpenText aria-hidden="true" />
            <span>{t('footer.memory')}</span>
          </a>
        </section>
      </div>
      <p className="site-footer-meta">Batch Downloader</p>
    </footer>
  );
}

function PublicErrorPage() {
  const t = useTranslation();
  const knownError = 'unexpected_error';

  return (
    <main className="content-page public-message-page">
      <section className="public-message-card" role="alert">
        <h1>{t(`error.${knownError}.title`)}</h1>
        <p>{t(`error.${knownError}.body`)}</p>
        <div className="public-message-actions">
          <Link className="primary-button" to="/login">{t('error.backToLogin')}</Link>
          <Link className="secondary-button" to="/">{t('error.backToHome')}</Link>
        </div>
      </section>
    </main>
  );
}

function LegalPage({ kind }: { kind: 'terms' | 'privacy' }) {
  const t = useTranslation();
  const lastUpdated = new Date(__LEGAL_LAST_UPDATED__);
  const formattedLastUpdated = new Intl.DateTimeFormat('es-ES', {
    dateStyle: 'long',
  }).format(lastUpdated);
  const sections = kind === 'terms'
    ? ['service', 'account', 'use', 'bundles', 'sources', 'downloads', 'search', 'availability', 'contact']
    : ['controller', 'data', 'purpose', 'technical', 'storage', 'publication', 'providers', 'retention', 'rights'];
  return (
    <main className="content-page legal-page">
      <header className="legal-page-header">
        <h1>{t(`legal.${kind}.title`)}</h1>
        <p>{t(`legal.${kind}.intro`)}</p>
        <p className="legal-last-updated">
          <span>{t('legal.lastUpdated')}</span>
          <time dateTime={lastUpdated.toISOString()}>{formattedLastUpdated}</time>
        </p>
      </header>
      <div className="legal-sections">
        {sections.map((section) => (
          <section key={section}>
            <h2>{t(`legal.${kind}.${section}.title`)}</h2>
            <p>{t(`legal.${kind}.${section}.body`)}</p>
            {['controller', 'service', 'rights', 'contact'].includes(section) ? (
              <a href="mailto:JoseGallardoC@protonmail.com">{t('legal.contact')}</a>
            ) : null}
            {section === 'providers' ? (
              <a href="https://resend.com/legal/dpa" target="_blank" rel="noreferrer">{t('legal.providerPolicy')}</a>
            ) : null}
            {section === 'rights' ? (
              <p><a href="https://www.aepd.es/derechos-y-deberes/conoce-tus-derechos" target="_blank" rel="noreferrer">{t('legal.authority')}</a></p>
            ) : null}
          </section>
        ))}
      </div>
    </main>
  );
}

function BundleRoute({ children }: { children: JSX.Element }) {
  const { id } = useParams();
  return id && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)
    ? children : <NotFoundPage />;
}

function NotFoundPage() {
  const t = useTranslation();
  return (
    <main className="content-page public-message-page">
      <section className="public-message-card">
        <h1>{t('error.notFound.title')}</h1>
        <p>{t('error.notFound.body')}</p>
        <Link className="primary-button" to="/">{t('error.backToHome')}</Link>
      </section>
    </main>
  );
}

function RequireAdmin({
  auth,
  checking,
  children,
}: {
  auth: AuthUser | null;
  checking: boolean;
  children: JSX.Element;
}) {
  const t = useTranslation();
  const location = useLocation();
  if (checking) return <main className="content-page"><p className="loading-label">{t('login.checkingSession')}</p></main>;
  if (!auth || auth.role !== 'ADMIN') return <Navigate to="/admin/login" replace state={{ from: location }} />;
  return children;
}

function RequireAccount({
  auth,
  checking,
  children,
}: {
  auth: AuthUser | null;
  checking: boolean;
  children: JSX.Element;
}) {
  const t = useTranslation();
  const location = useLocation();
  if (checking) return <main className="content-page"><p className="loading-label">{t('login.checkingSession')}</p></main>;
  if (!auth || auth.role !== 'USER') return <Navigate to="/login" replace state={{ from: location }} />;
  return children;
}

function AdminLayout({ onLogout }: { onLogout: () => void }) {
  const t = useTranslation();
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="admin-shell">
      <MobileAppHeader controls="admin-navigation" open={menuOpen} onClick={() => setMenuOpen(true)} />
      <ResponsivePanel id="admin-navigation" title={t('nav.admin')} open={menuOpen}
        onClose={() => setMenuOpen(false)} desktopClassName="sidebar-shell">
      <aside className="admin-sidebar">
        <Link className="brand admin-brand" to="/">
          <img className="brand-icon" src="/assets/icon.ico" alt="" aria-hidden="true" />
          <span className="brand-title">{t('app.title')}</span>
        </Link>
        <nav>
          <NavLink to="/admin" end><Home size={18} />{t('admin.layout.dashboard')}</NavLink>
          <NavLink to="/admin/apps"><PackagePlus size={18} />{t('admin.layout.apps')}</NavLink>
          <NavLink to="/admin/bundles"><Boxes size={18} />{t('admin.layout.bundles')}</NavLink>
          <NavLink to="/admin/scraper"><Play size={18} />{t('admin.layout.scraper')}</NavLink>
          <NavLink to="/admin/semantic"><BrainCircuit size={18} />{t('admin.layout.semantic')}</NavLink>
          <NavLink to="/admin/audit"><ListFilter size={18} />{t('admin.layout.audit')}</NavLink>
          <NavLink to="/admin/software-requests"><PackagePlus size={18} />{t('software.requests.title')}</NavLink>
        </nav>
        <button type="button" onClick={onLogout}><LogOut size={18} />{t('admin.layout.logout')}</button>
      </aside>
      </ResponsivePanel>
      <main className="admin-content">
        <RouteContent />
      </main>
    </div>
  );
}
