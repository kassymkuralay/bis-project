import { Suspense, useEffect, useRef, useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import type { Language, User } from "./types";
import { messages } from "./i18n";
import BackToTopButton from "./BackToTopButton";
import GlobalSearch from "./GlobalSearch";
import type { GymClass } from "./types";

export type AppPage =
  | "dashboard"
  | "classes"
  | "bookings"
  | "profile"
  | "trainers"
  | "manageClasses"
  | "users"
  | "adminBookings"
  | "attendance"
  | "payments"
  | "adminPayments"
  | "notifications"
  | "support"
  | "branches"
  | "memberships"
  | "guestPass"
  | "reviews"
  | "recovery"
  | "checkout";

export interface NavigationItem {
  page: AppPage;
  label: string;
  href: string;
  group?: "discover" | "activity" | "management";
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
  onSelectSearchClass: (gymClass: GymClass) => void;
  onSelectSearchTrainer: (trainerId: number) => void;
  onSelectSearchBranch: (branchId: number) => void;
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
    attendance: <><circle cx="12" cy="12" r="9" /><path d="m8 12 2.5 2.5L16.5 8" /></>,
    payments: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
    adminPayments: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
    notifications: <><path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z" /><path d="M10 20.5a2 2 0 0 0 4 0" /></>,
    support: <><path d="M4 5h16v12H9l-5 4z" /><path d="M8 9h8M8 13h5" /></>,
    branches: <><path d="M4 20V7l8-4 8 4v13" /><path d="M9 20v-6h6v6M4 8h16" /></>,
    memberships: <><path d="M4 6h16v14H4z" /><path d="M8 3v6M16 3v6M4 11h16M8 15h3" /></>,
    guestPass: <><path d="M4 7h16v13H4z" /><path d="M8 7V5a4 4 0 0 1 8 0v2" /><path d="M12 12v3" /></>,
    reviews: <><path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.4l6.1-.9z" /></>,
    recovery: <><path d="M4 7h16v13H4z" /><path d="m4 8 8 6 8-6" /><path d="M7 4h10" /></>,
    checkout: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
  };

  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">{paths[page]}</svg>;
}

function roleLabel(role: User["role"], t: AppLayoutProps["t"]): string {
  if (role === "admin") return t.roleAdmin;
  if (role === "staff") return t.roleStaff;
  if (role === "trainer") return t.roleTrainer;
  return t.roleMember;
}

export default function AppLayout(props: AppLayoutProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [desktopSidebarCollapsed, setDesktopSidebarCollapsed] = useState(() =>
    window.matchMedia("(min-width: 761px) and (max-width: 1040px)").matches,
  );
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const closeMenu = () => setMobileMenuOpen(false);
  useEffect(() => {
    document.title = `${props.pageTitle} — Form & Field`;
    document.documentElement.lang = props.language;
  }, [props.pageTitle, props.language]);
  useEffect(() => {
    if (!mobileMenuOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const sidebar = document.getElementById("primary-navigation");
    const firstAction = sidebar?.querySelector<HTMLElement>("a, button:not(:disabled)");
    firstAction?.focus();
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setMobileMenuOpen(false);
      if (event.key !== "Tab" || !sidebar) return;
      const focusable = Array.from(sidebar.querySelectorAll<HTMLElement>("a[href], button:not(:disabled)"));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
      menuButtonRef.current?.focus();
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

  function toggleNavigation() {
    if (window.matchMedia("(max-width: 760px)").matches) {
      setMobileMenuOpen((open) => !open);
      return;
    }
    setDesktopSidebarCollapsed((collapsed) => !collapsed);
  }
  const isMobileViewport = window.matchMedia("(max-width: 760px)").matches;
  const navigationExpanded = isMobileViewport ? mobileMenuOpen : !desktopSidebarCollapsed;
  const navigationToggleLabel = isMobileViewport
    ? mobileMenuOpen ? props.t.closeNavigation : props.t.openNavigation
    : desktopSidebarCollapsed ? props.t.expandNavigation : props.t.collapseNavigation;

  return (
    <div className={`app-shell workspace-shell${props.user ? " authenticated-shell" : " guest-shell"}${desktopSidebarCollapsed ? " is-sidebar-collapsed" : ""}`}>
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
          {props.navigation.map((item, index) => {
            const group = item.group ?? "discover";
            const previousGroup = index > 0 ? props.navigation[index - 1].group ?? "discover" : null;
            const groupLabel = group === "management" ? props.t.navManagement : group === "activity" ? props.t.navActivity : props.t.navDiscover;
            return <div className="sidebar-nav-item" key={item.page}>
              {group !== previousGroup && <div className="sidebar-group-label">{groupLabel}</div>}
              <a
              className={`sidebar-link${props.page === item.page || (item.page === "manageClasses" && props.page === "classes") ? " active" : ""}`}
              href={item.href}
              aria-current={props.page === item.page || (item.page === "manageClasses" && props.page === "classes") ? "page" : undefined}
                title={item.label}
                onClick={(event) => handleNavigate(event, item.page)}
              >
                <Icon page={item.page} />
                <span>{item.label}</span>
                {item.badge ? <span className="sidebar-badge" aria-label={`${item.badge}`}>{item.badge}</span> : null}
              </a>
            </div>;
          })}
        </nav>

        <div className="sidebar-bottom">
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
            type="button"
            ref={menuButtonRef}
            aria-label={navigationToggleLabel}
            aria-expanded={navigationExpanded}
            aria-controls="primary-navigation"
            onClick={toggleNavigation}
            className={`mobile-menu-button${mobileMenuOpen ? " is-open" : ""}`}
          >
            <span /><span /><span />
          </button>
          <a className="workspace-mobile-brand" href="/dashboard" onClick={(event) => handleNavigate(event, "dashboard")}>
            <span className="brand-mark"><span /></span>
            <span>form <i>&amp;</i> field</span>
          </a>
          {!props.user && <nav className="guest-top-navigation" aria-label={props.t.navigation}>
            {props.navigation.map((item) => <a
              key={item.page}
              className={`guest-top-link${props.page === item.page ? " active" : ""}`}
              href={item.href}
              aria-current={props.page === item.page ? "page" : undefined}
              onClick={(event) => handleNavigate(event, item.page)}
            >{item.label}</a>)}
          </nav>}
          <GlobalSearch
            language={props.language}
            t={props.t}
            onSelectClass={props.onSelectSearchClass}
            onSelectTrainer={props.onSelectSearchTrainer}
            onSelectBranch={props.onSelectSearchBranch}
          />
          {props.user && <span className="mobile-role-tag">{roleLabel(props.user.role, props.t)}</span>}
          {props.user ? (
            <div className="topbar-account-area">
              <button className="topbar-account" type="button" onClick={props.onAccount} aria-label={`${props.t.myAccount}: ${props.user.name}`}>
                <span className="avatar">{props.user.name.slice(0, 1).toUpperCase()}</span>
                <span className="topbar-account-copy"><strong>{props.user.name}</strong><small>{props.t.myAccount}</small></span>
              </button>
              <button className="topbar-account-signout" type="button" onClick={props.onLogout} disabled={props.busy}>{props.t.logout}</button>
            </div>
          ) : (
            <div className="topbar-guest-tools">
              <div className="topbar-language" aria-label={props.t.language}>
                {languageOptions.map((option) => <button key={option.value} type="button" className={props.language === option.value ? "selected" : ""} onClick={() => props.onLanguageChange(option.value)} aria-label={option.value === "en" ? props.t.english : option.value === "ru" ? props.t.russian : props.t.kazakh} aria-pressed={props.language === option.value}>{option.label}</button>)}
              </div>
              <div className="topbar-guest-actions">
                <button type="button" className="topbar-signin" onClick={props.onLogin}>{props.t.login}</button>
                <button type="button" className="topbar-register" onClick={props.onRegister}>{props.t.register}</button>
              </div>
            </div>
          )}
        </header>
        <main className="workspace-content" aria-labelledby="app-page-title">
          <h1 className="sr-only" id="app-page-title">{props.pageTitle}</h1>
          <Suspense fallback={<div className="protected-page-loading" role="status" aria-live="polite">{props.t.loading}</div>}>
            {props.children}
          </Suspense>
        </main>
        <footer className="workspace-footer">
          <a className="brand footer-brand" href="/dashboard" onClick={(event) => handleNavigate(event, "dashboard")}><span className="brand-mark"><span /></span><span>form <i>&amp;</i> field</span></a>
          <span>{props.t.footer}</span>
          <span>{props.t.footerLocation}</span>
        </footer>
        <BackToTopButton language={props.language} />
      </div>
    </div>
  );
}
