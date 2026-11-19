import { useEffect, useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import type { Language, User } from "./types";
import { messages } from "./i18n";

export type AppPage =
  | "dashboard"
  | "classes"
  | "bookings"
  | "profile"
  | "trainers"
  | "manageClasses"
  | "users"
  | "adminBookings"
  | "payments"
  | "adminPayments"
  | "notifications"
  | "support";

export interface NavigationItem {
  page: AppPage;
  label: string;
  href: string;
  badge?: number;
}

interface AppLayoutProps {
  children: ReactNode;
  page: AppPage;
  pageTitle: string;
  navigation: NavigationItem[];
  user: User | null;
  language: Language;
  t: typeof messages.en;
  busy: boolean;
  onNavigate: (event: MouseEvent<HTMLAnchorElement>, page: AppPage) => void;
  onLanguageChange: (language: Language) => void;
  onLogout: () => void;
  onLogin: () => void;
  onRegister: () => void;
  onAccount: () => void;
}

function Icon({ page }: { page: AppPage }) {
  const paths: Record<AppPage, ReactNode> = {
    dashboard: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    classes: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M16 3v4M8 3v4M3 10h18" /></>,
    bookings: <><path d="M5 4h14v17H5z" /><path d="m8 12 2.5 2.5L16 9" /></>,
    profile: <><circle cx="12" cy="8" r="3.5" /><path d="M5 21v-1.5a7 7 0 0 1 14 0V21z" /></>,
    trainers: <><circle cx="9" cy="8" r="3" /><path d="M3 20v-1a6 6 0 0 1 12 0v1M16 5.5a3 3 0 0 1 0 5.8M18 14a5 5 0 0 1 3 4.6V20" /></>,
    manageClasses: <><path d="M4 5h16M4 12h10M4 19h8" /><path d="m17 15 4 4-4 4" transform="translate(0 -2)" /></>,
    users: <><circle cx="9" cy="8" r="3" /><path d="M3 20v-1a6 6 0 0 1 12 0v1M16 5a3 3 0 0 1 0 6M18 14a5 5 0 0 1 3 5" /></>,
    adminBookings: <><path d="M5 4h14v17H5z" /><path d="M8 9h8M8 13h8M8 17h5" /></>,
    payments: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
    adminPayments: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
    notifications: <><path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z" /><path d="M10 20.5a2 2 0 0 0 4 0" /></>,
    support: <><path d="M4 5h16v12H9l-5 4z" /><path d="M8 9h8M8 13h5" /></>,
  };

  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">{paths[page]}</svg>;
}

export default function AppLayout(props: AppLayoutProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const closeMenu = () => setMobileMenuOpen(false);
  useEffect(() => {
    if (!mobileMenuOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setMobileMenuOpen(false);
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [mobileMenuOpen]);
  const languageOptions: { value: Language; label: string }[] = [
    { value: "en", label: "EN" },
    { value: "ru", label: "RU" },
    { value: "kk", label: "KZ" },
  ];

  function handleNavigate(event: MouseEvent<HTMLAnchorElement>, page: AppPage) {
    closeMenu();
    props.onNavigate(event, page);
  }

  return (
    <div className="app-shell workspace-shell">
      {mobileMenuOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label={props.t.closeNavigation}
          onClick={closeMenu}
        />
      )}
      <aside className={`workspace-sidebar${mobileMenuOpen ? " is-open" : ""}`} id="primary-navigation" aria-label={props.t.navigation}>
        <a className="workspace-brand" href="/dashboard" onClick={(event) => handleNavigate(event, "dashboard")}>
          <span className="brand-mark"><span /></span>
          <span>form <i>&amp;</i> field</span>
        </a>
        <div className="sidebar-section-label">{props.t.navigation}</div>
        <nav className="sidebar-nav">
          {props.navigation.map((item) => (
            <a
              className={`sidebar-link${props.page === item.page ? " active" : ""}`}
              key={item.page}
              href={item.href}
              aria-current={props.page === item.page ? "page" : undefined}
              onClick={(event) => handleNavigate(event, item.page)}
            >
              <Icon page={item.page} />
              <span>{item.label}</span>
              {item.badge ? <span className="sidebar-badge" aria-label={`${item.badge}`}>{item.badge}</span> : null}
            </a>
          ))}
        </nav>

        <div className="sidebar-bottom">
          {props.user ? (
            <>
              <button className="sidebar-user" type="button" onClick={() => { closeMenu(); props.onAccount(); }}>
                <span className="avatar">{props.user.name.slice(0, 1).toUpperCase()}</span>
                <span className="sidebar-user-copy">
                  <strong>{props.user.name}</strong>
                  <small>{props.user.email}</small>
                </span>
                <span className="sidebar-account-arrow" aria-hidden="true">↗</span>
              </button>
              <button className="sidebar-signout" type="button" onClick={() => { closeMenu(); props.onLogout(); }} disabled={props.busy}>
                <span aria-hidden="true">↗</span>{props.t.logout}
              </button>
            </>
          ) : (
            <div className="sidebar-guest-actions">
              <button className="sidebar-login" type="button" onClick={() => { closeMenu(); props.onLogin(); }}>
                {props.t.login}<span aria-hidden="true">↗</span>
              </button>
              <button className="sidebar-register" type="button" onClick={() => { closeMenu(); props.onRegister(); }}>
                {props.t.register}<span aria-hidden="true">↗</span>
              </button>
            </div>
          )}
          <div className="sidebar-language" aria-label={props.t.language}>
            {languageOptions.map((option) => (
              <button
                key={option.value}
                type="button"
                className={props.language === option.value ? "selected" : ""}
                onClick={() => props.onLanguageChange(option.value)}
                aria-label={option.value === "en" ? props.t.english : option.value === "ru" ? props.t.russian : props.t.kazakh}
                aria-pressed={props.language === option.value}
              >{option.label}</button>
            ))}
          </div>
        </div>
      </aside>

      <div className="workspace-main">
        <header className="workspace-topbar">
          <button
            className="mobile-menu-button"
            type="button"
            aria-label={mobileMenuOpen ? props.t.closeNavigation : props.t.openNavigation}
            aria-expanded={mobileMenuOpen}
            aria-controls="primary-navigation"
            onClick={() => setMobileMenuOpen((open) => !open)}
          >
            <span /><span /><span />
          </button>
          <a className="workspace-mobile-brand" href="/dashboard" onClick={(event) => handleNavigate(event, "dashboard")}>
            <span className="brand-mark"><span /></span>
            <span>form <i>&amp;</i> field</span>
          </a>
          <span className="mobile-role-tag">{props.user?.role ? props.t[`role${props.user.role[0].toUpperCase()}${props.user.role.slice(1)}` as "roleMember" | "roleStaff" | "roleAdmin"] : ""}</span>
          {props.user ? (
            <button className="topbar-account" type="button" onClick={props.onAccount} aria-label={`${props.t.myAccount}: ${props.user.name}`}>
              <span className="avatar">{props.user.name.slice(0, 1).toUpperCase()}</span>
              <span className="topbar-account-copy"><strong>{props.user.name}</strong><small>{props.t.myAccount}</small></span>
              <span className="topbar-account-arrow" aria-hidden="true">↗</span>
            </button>
          ) : (
            <div className="topbar-guest-actions">
              <button type="button" className="topbar-signin" onClick={props.onLogin}>{props.t.login}</button>
              <button type="button" className="topbar-register" onClick={props.onRegister}>{props.t.register}<span aria-hidden="true">↗</span></button>
            </div>
          )}
        </header>
        <header className="workspace-page-header">
          <div>
            <span className="workspace-eyebrow">{props.user?.role ? props.t[`role${props.user.role[0].toUpperCase()}${props.user.role.slice(1)}` as "roleMember" | "roleStaff" | "roleAdmin"] : props.t.welcome}</span>
            <h1>{props.pageTitle}</h1>
          </div>
          {props.user && <span className={`role-tag role-${props.user.role}`}>{props.t[`role${props.user.role[0].toUpperCase()}${props.user.role.slice(1)}` as "roleMember" | "roleStaff" | "roleAdmin"]}</span>}
        </header>
        <main className="workspace-content">{props.children}</main>
        <footer className="workspace-footer">
          <a className="brand footer-brand" href="/dashboard" onClick={(event) => handleNavigate(event, "dashboard")}><span className="brand-mark"><span /></span><span>form <i>&amp;</i> field</span></a>
          <span>{props.t.footer}</span>
          <span>{props.t.footerLocation}</span>
        </footer>
      </div>
    </div>
  );
}
