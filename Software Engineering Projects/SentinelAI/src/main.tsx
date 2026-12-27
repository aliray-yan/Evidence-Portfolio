import React, { createContext, useContext, useEffect, useState } from 'react';
import ReactDOM from 'react-dom/client';
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  Bell,
  Check,
  ClipboardList,
  FileLock2,
  LayoutDashboard,
  LogOut,
  Menu,
  Search,
  Settings2,
  Shield,
  Upload,
  X,
} from 'lucide-react';
import { api, post, setCsrf } from './api';
import { PublicConfig, User, roleNames } from './types';
import { ErrorPanel, Skeleton, Unavailable, useTitle } from './components';
import { Dashboard, Cases } from './pages/Overview';
import Investigation from './pages/Investigation';
import Capture from './pages/Capture';
import Live from './pages/Live';
import Alerts from './pages/Alerts';
import { Admin, Audit, Health } from './pages/Admin';
import './styles.css';

type SignIn = { user: User; csrf: string };
type AuthState = { user: User; notify: (message: string) => void; logout: () => Promise<void> };
const Context = createContext<AuthState>(null!);
export const useApp = () => useContext(Context);

class Boundary extends React.Component<{ children: React.ReactNode }, { error: boolean }> {
  state = { error: false };
  static getDerivedStateFromError() {
    return { error: true };
  }
  render() {
    return this.state.error ? (
      <main className="fatal">
        <ErrorPanel
          message="The interface encountered an unexpected problem. Reload to recover your saved work."
          retry={() => window.location.reload()}
        />
      </main>
    ) : (
      this.props.children
    );
  }
}

function AuthRoot() {
  const [user, setUser] = useState<User | null>(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [toast, setToast] = useState('');
  const load = () => {
    setLoading(true);
    setError('');
    api<SignIn>('/auth/me')
      .then((r) => {
        setUser(r.user);
        setCsrf(r.csrf);
      })
      .catch((e) => {
        if (e.status !== 401) setError(e.message);
      })
      .finally(() => setLoading(false));
  };
  useEffect(() => {
    load();
    const expired = () => {
      setUser(null);
      setCsrf('');
      setError('Your session expired. Sign in again to continue.');
    };
    window.addEventListener('session-expired', expired);
    return () => window.removeEventListener('session-expired', expired);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(''), 5500);
    return () => clearTimeout(timer);
  }, [toast]);
  if (loading)
    return (
      <div className="auth-loading">
        <Brand />
        <Skeleton />
      </div>
    );
  if (!user)
    return (
      <Login
        initialError={error}
        onLogin={(r) => {
          setUser(r.user);
          setCsrf(r.csrf);
          setError('');
        }}
      />
    );
  return (
    <Context.Provider
      value={{
        user,
        notify: setToast,
        logout: async () => {
          await post('/auth/logout');
          setUser(null);
          setCsrf('');
        },
      }}
    >
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Dashboard />} />
          <Route path="cases" element={<Cases />} />
          <Route path="cases/:id" element={<Investigation />} />
          <Route path="capture" element={user.role === 'responder' ? <Navigate to="/" replace /> : <Capture />} />
          <Route path="live" element={<Live />} />
          <Route path="live/:id" element={<Live />} />
          <Route
            path="alerts"
            element={['supervisor', 'responder', 'admin'].includes(user.role) ? <Alerts /> : <Denied />}
          />
          <Route path="health" element={<Health />} />
          <Route path="admin" element={user.role === 'admin' ? <Admin /> : <Denied />} />
          <Route path="audit" element={user.role === 'admin' ? <Audit /> : <Denied />} />
          <Route path="*" element={<Missing />} />
        </Route>
      </Routes>
      <div role="status">
        {toast && (
          <div className="toast">
            <Check size={18} />
            {toast}
            <button className="icon-button" onClick={() => setToast('')} aria-label="Dismiss notification">
              <X size={16} />
            </button>
          </div>
        )}
      </div>
    </Context.Provider>
  );
}
function Missing() {
  useTitle('Page not found');
  return (
    <div className="empty">
      <h1>Page not found</h1>
      <Link className="button" to="/">
        Return to overview
      </Link>
    </div>
  );
}
function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark">
        <Shield size={23} strokeWidth={1.7} />
      </span>
      <div>
        Sentinel<span>AI</span>
        <small>Evidence & oversight</small>
      </div>
    </div>
  );
}
function Denied() {
  useTitle('Restricted page');
  return (
    <Unavailable
      title="Restricted page"
      message="This page is restricted to an authorized role. Your access has not changed."
      back="/"
      backLabel="Return to overview"
    />
  );
}
function Login({ onLogin, initialError }: { onLogin: (r: SignIn) => void; initialError: string }) {
  const [demo, setDemo] = useState<User[]>([]),
    [mode, setMode] = useState('demo'),
    [selected, setSelected] = useState('demo-supervisor'),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(initialError);
  useEffect(() => {
    api<PublicConfig>('/public/config')
      .then((c) => {
        if (c.demo)
          api<User[]>('/auth/demo-users')
            .then(setDemo)
            .catch((e) => {
              setMode('account');
              setError(e.message);
            });
        else setMode('account');
      })
      .catch((e) => setError(e.message));
  }, []);
  useTitle('Sign in');
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError('');
    try {
      onLogin(
        await post<SignIn>(
          mode === 'demo' ? '/auth/demo' : '/auth/login',
          mode === 'demo' ? { user_id: selected } : { email: form.get('email'), password: form.get('password') },
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="login-layout">
      <aside className="login-story">
        <Brand />
        <div>
          <span className="login-symbol">
            <FileLock2 size={58} strokeWidth={1} />
          </span>
          <h1>
            Clarity in every
            <br />
            critical moment.
          </h1>
          <p>Bring the evidence together. Understand the context. Keep people at the center of every decision.</p>
          <div className="login-principles">
            <span>
              <Shield size={17} />
              Protected evidence
            </span>
            <span>
              <ClipboardList size={17} />
              Human oversight
            </span>
          </div>
        </div>
        <p className="login-foot">Decision support. Evidence preservation. Accountability.</p>
      </aside>
      <main className="login-main">
        <div className="login-form">
          <span className="mobile-brand">
            <Brand />
          </span>
          <h2>Welcome to SentinelAI</h2>
          <p className="muted">Sign in to your evidence review workspace.</p>
          {demo.length > 0 && (
            <div className="tabs" role="group" aria-label="Sign-in method">
              <button
                aria-pressed={mode === 'demo'}
                className={mode === 'demo' ? 'active' : ''}
                onClick={() => setMode('demo')}
              >
                Local demonstration
              </button>
              <button
                aria-pressed={mode === 'account'}
                className={mode === 'account' ? 'active' : ''}
                onClick={() => setMode('account')}
              >
                Account sign-in
              </button>
            </div>
          )}
          <form onSubmit={submit}>
            {mode === 'demo' ? (
              <>
                <div className="notice warning">
                  <Shield size={20} />
                  <div>
                    <strong>A safe space to explore</strong>
                    <p>
                      Choose a demo role. Seeded scenarios are synthetic; alerts stay in this application. No emergency
                      services are contacted.
                    </p>
                  </div>
                </div>
                <label>
                  Workspace role
                  <select value={selected} onChange={(e) => setSelected(e.target.value)}>
                    {demo.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name} · {roleNames[u.role]}
                      </option>
                    ))}
                  </select>
                </label>
                <p className="field-help">
                  Local demo accounts require no password. Disable demo mode before deployment.
                </p>
              </>
            ) : (
              <>
                <label>
                  Email address
                  <input name="email" type="email" autoComplete="username" required placeholder="you@organization.pk" />
                </label>
                <label>
                  Password
                  <input name="password" type="password" autoComplete="current-password" required />
                </label>
                <p className="field-help">
                  An administrator must provision your account. There are no default production credentials.
                </p>
              </>
            )}
            {error && <ErrorPanel message={error} />}
            <button className="button full" disabled={busy || (mode === 'demo' && !demo.length)}>
              {busy ? 'Signing in…' : mode === 'demo' ? 'Enter demonstration' : 'Sign in'}
              <ArrowRight size={17} />
            </button>
          </form>
          <p className="login-disclaimer">
            Findings support investigation. A phrase, gesture, or risk score never establishes guilt.
          </p>
        </div>
      </main>
    </div>
  );
}
function Shell() {
  const { user, logout, notify } = useApp();
  const [mobile, setMobile] = useState(false),
    [search, setSearch] = useState('');
  const navigate = useNavigate(),
    location = useLocation();
  useEffect(() => {
    setMobile(false);
    document.getElementById('main-content')?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [location.pathname]);
  useEffect(() => {
    if (!mobile) return;
    const frame = requestAnimationFrame(() => document.querySelector<HTMLElement>('.sidebar nav a')?.focus());
    const close = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobile(false);
        document.querySelector<HTMLElement>('.mobile-menu')?.focus();
      }
    };
    document.addEventListener('keydown', close);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener('keydown', close);
    };
  }, [mobile]);
  const links = [
    { to: '/', label: 'Overview', icon: LayoutDashboard },
    { to: '/cases', label: 'Case queue', icon: ClipboardList },
    { to: '/live', label: 'Live cameras', icon: Activity },
    ...(user.role !== 'responder' ? [{ to: '/capture', label: 'Capture & upload', icon: Upload }] : []),
    ...(['supervisor', 'admin', 'responder'].includes(user.role)
      ? [{ to: '/alerts', label: 'Alert center', icon: Bell }]
      : []),
  ];
  return (
    <div className="app">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      {mobile && <button className="sidebar-backdrop" onClick={() => setMobile(false)} aria-label="Close navigation" />}
      <aside aria-label="Workspace navigation" className={'sidebar ' + (mobile ? 'open' : '')}>
        <Brand />
        <div className="workspace-tag">
          <span className="online-dot" />
          {user.demo ? 'Demonstration workspace' : 'Local workspace'}
        </div>
        <nav aria-label="Main navigation">
          <p className="nav-group">Workspace</p>
          {links.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === '/'}>
              <Icon size={18} />
              {label}
            </NavLink>
          ))}
          <p className="nav-group">Governance</p>
          <NavLink to="/health">
            <Activity size={18} />
            System health
          </NavLink>
          {user.role === 'admin' && (
            <>
              <NavLink to="/audit">
                <FileLock2 size={18} />
                Audit trail
              </NavLink>
              <NavLink to="/admin">
                <Settings2 size={18} />
                Administration
              </NavLink>
            </>
          )}
        </nav>
        <div className="sidebar-bottom">
          <div className="oversight">
            <Shield size={19} />
            <strong>Human judgment comes first</strong>
            <p>Every flag is a starting point for review, never a verdict.</p>
          </div>
          <div className="profile">
            <span className="avatar">{user.name.slice(0, 1)}</span>
            <div>
              <strong>{user.name.split(' · ')[0]}</strong>
              <small>{roleNames[user.role]}</small>
            </div>
            <button
              className="icon-button"
              aria-label="Sign out"
              title="Sign out"
              onClick={() => logout().catch((e) => notify(e.message))}
            >
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>
      <div className="main-wrap">
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            onClick={() => setMobile(!mobile)}
            aria-label="Toggle navigation"
            aria-expanded={mobile}
          >
            <Menu size={21} />
          </button>
          <div className="breadcrumb">
            Workspace <span>/</span>{' '}
            <strong>
              {location.pathname.startsWith('/cases/')
                ? 'Investigation'
                : location.pathname.startsWith('/live/')
                  ? 'Live camera'
                  : {
                      '/': 'Overview',
                      '/cases': 'Case queue',
                      '/live': 'Live cameras',
                      '/capture': 'Evidence capture',
                      '/alerts': 'Alert center',
                      '/admin': 'Administration',
                      '/audit': 'Audit trail',
                      '/health': 'System health',
                    }[location.pathname] || 'Page'}
            </strong>
          </div>
          <form
            className="global-search"
            onSubmit={(e) => {
              e.preventDefault();
              navigate('/cases?q=' + encodeURIComponent(search));
            }}
          >
            <Search size={16} />
            <input
              aria-label="Search cases"
              placeholder="Search cases or case ID…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <button aria-label="Submit search">
              <ArrowRight size={15} />
            </button>
          </form>
          <span className="top-role">
            <Shield size={14} />
            {user.demo ? 'Demo access' : 'Signed in'}
          </span>
        </header>
        <div className="environment-banner" role="region" aria-label="Workspace environment">
          <span className="environment-label">{user.demo ? 'LOCAL DEMO' : 'LOCAL INSTANCE'}</span>
          <span>
            {user.demo
              ? 'Synthetic scenarios are labeled. Real uploads are processed separately.'
              : 'Evidence access is authorized and audited.'}
          </span>
          <Link to="/health">
            View capabilities <ArrowRight size={13} />
          </Link>
        </div>
        <main id="main-content" tabIndex={-1} className="content">
          <Outlet />
        </main>
        <footer className="app-footer">
          <span>SentinelAI · Evidence-centered human oversight</span>
          <span>All timestamps in Pakistan Standard Time</span>
        </footer>
      </div>
    </div>
  );
}
ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Boundary>
      <BrowserRouter>
        <AuthRoot />
      </BrowserRouter>
    </Boundary>
  </React.StrictMode>,
);
