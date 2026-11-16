import type { FormEvent } from "react";
import AdminOverview from "./AdminOverview";
import type { AppPage } from "./AppLayout";
import type { messages } from "./i18n";
import type { AuthMode } from "./types";
import type { Booking, GymClass, Language, Trainer, User } from "./types";

type Translations = typeof messages.en;

interface DashboardPageProps {
  user: User | null;
  token: string;
  bookings: Booking[];
  upcomingCount: number;
  classes: GymClass[];
  trainers: Trainer[];
  language: Language;
  t: Translations;
  busy: boolean;
  authMode: AuthMode;
  authName: string;
  authEmail: string;
  authPassword: string;
  authError: string;
  onAuthModeChange: (mode: AuthMode) => void;
  onAuthNameChange: (value: string) => void;
  onAuthEmailChange: (value: string) => void;
  onAuthPasswordChange: (value: string) => void;
  onAuthErrorClear: () => void;
  onSubmitAuth: (event: FormEvent<HTMLFormElement>) => void;
  onNavigate: (page: AppPage) => void;
}

export default function DashboardPage(props: DashboardPageProps) {
  const { user, t } = props;

  return (
    <div className="dashboard-page">
      {user?.role === "admin" && props.token ? (
        <AdminOverview token={props.token} language={props.language} view="dashboard" />
      ) : user ? (
        <section className="dashboard-welcome-panel" aria-labelledby="dashboard-welcome-title">
          <div className="dashboard-welcome-copy">
            <div className="section-kicker"><span>01</span> / {t.dashboard}</div>
            <h2 id="dashboard-welcome-title">{t.dashboardTitle}, {user.name.split(" ")[0]}<span className="heading-period">.</span></h2>
            <p>{t.dashboardIntro}</p>
          </div>
          <div className="dashboard-stats">
            {user.role === "member" ? (
              <>
                <article className="dashboard-stat"><span>{t.totalBookings}</span><strong>{props.bookings.length}</strong><small>{t.activeBookingsNote}</small></article>
                <article className="dashboard-stat dashboard-stat-light"><span>{t.upcomingClasses}</span><strong>{props.upcomingCount}</strong><small>{t.upcomingCountNote}</small></article>
              </>
            ) : (
              <>
                <article className="dashboard-stat"><span>{t.schedule}</span><strong>{props.classes.length}</strong><small>{t.dashboardClassesNote}</small></article>
                <article className="dashboard-stat dashboard-stat-light"><span>{t.trainers}</span><strong>{props.trainers.length}</strong><small>{t.dashboardTrainersNote}</small></article>
              </>
            )}
          </div>
          <div className="dashboard-quick-links">
            <button type="button" className="outline-button" onClick={() => props.onNavigate("classes")}>{t.browseClasses}<span aria-hidden="true">↗</span></button>
            {user.role === "member" && <button type="button" className="text-button" onClick={() => props.onNavigate("bookings")}>{t.myBookings}<span className="booking-count">{props.bookings.length}</span></button>}
            {user.role === "staff" && <button type="button" className="text-button" onClick={() => props.onNavigate("manageClasses")}>{t.classEditor}<span aria-hidden="true">↗</span></button>}
          </div>
        </section>
      ) : (
        <>
          <section className="hero">
            <div className="hero-copy">
              <div className="eyebrow"><span className="eyebrow-line" />{t.eyebrow}</div>
              <h1>{t.titleLine1}<br />{t.titleLine2} <em>{t.titleAccent}</em></h1>
              <p className="hero-intro">{t.intro}</p>
              <button className="hero-link" type="button" onClick={() => props.onNavigate("classes")}>
                <span className="hero-link-icon">↓</span>{t.schedule}
              </button>
              <div className="hero-note"><span className="note-spark">✳</span><span>01 / {t.heroNote}</span></div>
            </div>
            <div className="hero-image" role="img" aria-label={t.heroImageAlt}>
              <div className="image-caption"><span className="caption-dot" /> {t.heroImageCaption}</div>
              <div className="hero-sticker"><span className="sticker-top">{t.stickerTop}</span><span className="sticker-mark">↗</span><span className="sticker-bottom">{t.stickerBottom}</span></div>
            </div>
            <div className="hero-index">{t.heroIndex}</div>
          </section>
          <div className="dashboard-account-grid">
            <section className="account-card" id="account-card">
              <div className="card-topline"><span className="card-orbit">✳</span><span>{props.authMode === "login" ? t.accountPrompt : t.join}</span></div>
              <h2>{props.authMode === "login" ? t.welcome : t.join}<br /><em>{t.joinSubtitle}</em></h2>
              <p className="account-subtext">{props.authMode === "login" ? t.accountPrompt : t.authRegisterPrompt}</p>
              <div className="auth-tabs">
                <button type="button" className={props.authMode === "login" ? "active" : ""} onClick={() => { props.onAuthModeChange("login"); props.onAuthErrorClear(); }}>{t.login}</button>
                <button type="button" className={props.authMode === "register" ? "active" : ""} onClick={() => { props.onAuthModeChange("register"); props.onAuthErrorClear(); }}>{t.register}</button>
              </div>
              {props.authError && <div className="message message-error auth-message" role="alert" aria-atomic="true"><span aria-hidden="true">!</span><span className="auth-message-text">{props.authError}</span><button type="button" onClick={props.onAuthErrorClear} aria-label={t.dismissMessage}>×</button></div>}
              <form className="auth-form" onSubmit={props.onSubmitAuth}>
                {props.authMode === "register" && <label>{t.fullName}<input required minLength={2} maxLength={100} value={props.authName} onChange={(event) => props.onAuthNameChange(event.target.value)} placeholder={t.yourName} autoComplete="name" /></label>}
                <label>{t.email}<input required type="email" maxLength={254} value={props.authEmail} onChange={(event) => props.onAuthEmailChange(event.target.value)} placeholder="you@example.com" autoComplete="email" /></label>
                <label>{t.password}<input required minLength={props.authMode === "register" ? 10 : 1} maxLength={128} type="password" value={props.authPassword} onChange={(event) => props.onAuthPasswordChange(event.target.value)} autoComplete={props.authMode === "login" ? "current-password" : "new-password"} /></label>
                {props.authMode === "register" && <span className="form-hint">{t.passwordHint}</span>}
                <button className="submit-button" type="submit" disabled={props.busy}>{props.busy ? "…" : props.authMode === "login" ? t.login : t.register}<span aria-hidden="true">↗</span></button>
              </form>
              <div className="secure-note"><span>⌑</span> {t.privateDetails}</div>
              <div className="card-corner">FF / 01</div>
            </section>
            <aside className="quote-card"><span className="quote-mark">“</span><blockquote>{t.quote}</blockquote><div className="quote-credit"><span /> {t.quoteCredit}</div></aside>
          </div>
        </>
      )}
    </div>
  );
}
