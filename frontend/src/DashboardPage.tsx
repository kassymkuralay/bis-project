import type { FormEvent } from "react";
import AdminOverview from "./AdminOverview";
import { BookingCard } from "./MemberBookingsPage";
import { notificationsTitle } from "./NotificationsPanel";
import type { AppPage } from "./AppLayout";
import type { messages } from "./i18n";
import type { AuthMode, Booking, GymClass, Language, Membership, PaymentHistoryItem, Trainer, User } from "./types";
import { almatyDateKey, formatLocalizedDate } from "./dateFormat";

type Translations = typeof messages.en;

interface DashboardPageProps {
  user: User | null;
  token: string;
  bookings: Booking[];
  upcomingBookings: Booking[];
  bookingsLoading: boolean;
  upcomingCount: number;
  memberships: Membership[];
  paymentHistory: PaymentHistoryItem[];
  paymentHistoryLoading: boolean;
  classes: GymClass[];
  classesLoading: boolean;
  classesError: string;
  onRetryClasses: () => void;
  trainers: Trainer[];
  trainersLoading: boolean;
  trainersError: string;
  language: Language;
  t: Translations;
  busy: boolean;
  authMode: AuthMode;
  authName: string;
  authEmail: string;
  authPassword: string;
  authDateOfBirth: string;
  authPhone: string;
  authGender: string;
  authTermsAccepted: boolean;
  authPrivacyAccepted: boolean;
  authMarketingOptIn: boolean;
  authError: string;
  onAuthModeChange: (mode: AuthMode) => void;
  onAuthNameChange: (value: string) => void;
  onAuthEmailChange: (value: string) => void;
  onAuthPasswordChange: (value: string) => void;
  onAuthDateOfBirthChange: (value: string) => void;
  onAuthPhoneChange: (value: string) => void;
  onAuthGenderChange: (value: string) => void;
  onAuthTermsAcceptedChange: (value: boolean) => void;
  onAuthPrivacyAcceptedChange: (value: boolean) => void;
  onAuthMarketingOptInChange: (value: boolean) => void;
  onAuthErrorClear: () => void;
  onSubmitAuth: (event: FormEvent<HTMLFormElement>) => void;
  onNavigate: (page: AppPage) => void;
}

function formatClassTime(value: string, language: Language): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return formatLocalizedDate(date, language, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function DashboardPage(props: DashboardPageProps) {
  const { user, t } = props;
  const activeBookings = props.bookings.filter((booking) => booking.status === "booked" || booking.status === "confirmed");
  const activeMembership = props.memberships.find((membership) => membership.status === "active");
  const recentPayments = [...props.paymentHistory]
    .sort((first, second) => (Date.parse(second.payment_date ?? "") || 0) - (Date.parse(first.payment_date ?? "") || 0))
    .slice(0, 3);
  const recentBooking = [...props.bookings].sort(
    (first, second) =>
      Date.parse(second.created_at ?? second.gym_class.starts_at) -
      Date.parse(first.created_at ?? first.gym_class.starts_at),
  )[0];
  const upcomingClasses = props.classes
    .filter((gymClass) => Date.parse(gymClass.starts_at) >= Date.now())
    .sort((first, second) => Date.parse(first.starts_at) - Date.parse(second.starts_at))
    .slice(0, 3);

  if (user?.role === "admin" && props.token) {
    return (
      <div className="dashboard-page">
        <div className="dashboard-admin-intro">
          <div className="section-kicker"><span>01</span> / {t.dashboard}</div>
          <h2>{t.dashboardTitle}, {user.name.split(" ")[0]}<span className="heading-period">.</span></h2>
          <p>{t.dashboardIntro}</p>
        </div>
        <AdminOverview token={props.token} language={props.language} view="dashboard" />
        <section className="dashboard-quick-panel" aria-labelledby="admin-quick-actions-title">
          <h3 id="admin-quick-actions-title">{t.quickActions}</h3>
          <div className="dashboard-quick-actions">
            <button className="outline-button" type="button" onClick={() => props.onNavigate("users")}>{t.users}<span aria-hidden="true">↗</span></button>
            <button className="outline-button" type="button" onClick={() => props.onNavigate("manageClasses")}>{t.classEditor}<span aria-hidden="true">↗</span></button>
            <button className="outline-button" type="button" onClick={() => props.onNavigate("adminBookings")}>{t.allBookings}<span aria-hidden="true">↗</span></button>
            <button className="outline-button" type="button" onClick={() => props.onNavigate("adminPayments")}>{t.payments}<span aria-hidden="true">↗</span></button>
            <button className="outline-button" type="button" onClick={() => props.onNavigate("trainers")}>{t.trainers}<span aria-hidden="true">↗</span></button>
            <button className="outline-button" type="button" onClick={() => props.onNavigate("notifications")}>{notificationsTitle(props.language)}<span aria-hidden="true">↗</span></button>
          </div>
        </section>
      </div>
    );
  }

  if (user) {
    return (
      <div className="dashboard-page">
        <section className="dashboard-welcome-panel" aria-labelledby="dashboard-welcome-title">
          <div className="dashboard-welcome-copy">
            <div className="section-kicker"><span>01</span> / {t.dashboard}</div>
            <h2 id="dashboard-welcome-title">{t.dashboardTitle}, {user.name.split(" ")[0]}<span className="heading-period">.</span></h2>
            <p>{t.dashboardIntro}</p>
          </div>
          <div className="dashboard-stats">
            {user.role === "member" ? (
              <>
                <article className="dashboard-stat"><span>{t.activeBookingSummary}</span><strong>{activeBookings.length}</strong><small>{t.activeBookingsNote}</small></article>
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
            {user.role === "member" && <>
              <button type="button" className="text-button" onClick={() => props.onNavigate("bookings")}>{t.myBookings}<span className="booking-count">{activeBookings.length}</span></button>
              <button type="button" className="text-button" onClick={() => props.onNavigate("trainers")}>{t.trainers}<span aria-hidden="true">↗</span></button>
              <button type="button" className="text-button" onClick={() => props.onNavigate("memberships")}>{t.memberships}<span aria-hidden="true">↗</span></button>
              <button type="button" className="text-button" onClick={() => props.onNavigate("payments")}>{t.payments}<span aria-hidden="true">↗</span></button>
            </>}
            {user.role === "staff" && <>
              <button type="button" className="text-button" onClick={() => props.onNavigate("manageClasses")}>{t.classEditor}<span aria-hidden="true">↗</span></button>
              <button type="button" className="text-button" onClick={() => props.onNavigate("trainers")}>{t.trainers}<span aria-hidden="true">↗</span></button>
            </>}
          </div>
        </section>

        {user.role === "member" ? (
          <>
          <div className="dashboard-detail-grid">
            <section className="dashboard-detail-card" aria-labelledby="member-upcoming-title">
              <div className="dashboard-detail-heading">
                <div><h3 id="member-upcoming-title">{t.upcomingClasses}</h3><p>{t.upcomingListNote}</p></div>
                <span className="dashboard-mini-count">{String(props.upcomingBookings.length).padStart(2, "0")}</span>
              </div>
              {props.bookingsLoading ? (
                <div className="dashboard-mini-empty" role="status" aria-live="polite">{t.loading}</div>
              ) : props.upcomingBookings.length > 0 ? (
                <div className="dashboard-booking-list">
                  {props.upcomingBookings.slice(0, 3).map((booking) => (
                    <BookingCard key={booking.id} booking={booking} language={props.language} t={t} busy={props.busy} />
                  ))}
                </div>
              ) : (
                <div className="dashboard-empty">
                  <strong>{t.noUpcomingBookings}</strong>
                  <span>{activeBookings.length === 0 ? t.noBookingsHint : t.noUpcomingHint}</span>
                  <button className="dashboard-empty-link" type="button" onClick={() => props.onNavigate("classes")}>{t.exploreClasses}<span aria-hidden="true">↗</span></button>
                </div>
              )}
            </section>
            <section className="dashboard-detail-card dashboard-recent-card" aria-labelledby="member-recent-title">
              <div className="dashboard-detail-heading">
                <div><h3 id="member-recent-title">{t.recentBooking}</h3><p>{t.recentBookingNote}</p></div>
              </div>
              {props.bookingsLoading ? (
                <div className="dashboard-mini-empty" role="status" aria-live="polite">{t.loading}</div>
              ) : recentBooking ? (
                <div className="dashboard-booking-list">
                  <BookingCard booking={recentBooking} language={props.language} t={t} busy={props.busy} kicker={t.recentBooking} />
                </div>
              ) : (
                <div className="dashboard-mini-empty"><strong>{t.noRecentBooking}</strong><span>{t.noBookingsHint}</span></div>
              )}
            </section>
          </div>
          <section className="member-dashboard-summary-grid" aria-label={t.memberOverview}>
            <article className="dashboard-detail-card member-dashboard-summary-card">
              <div className="dashboard-detail-heading"><div><h3>{t.currentMembership}</h3><p>{t.membershipAccessSummary}</p></div></div>
              {activeMembership ? <>
                <strong className="member-summary-value">{activeMembership.plan_name}</strong>
                <p>{activeMembership.access_scope === "all_branches" ? t.allBranchesAccess : activeMembership.branch_name || t.notAvailable}</p>
                {activeMembership.end_date && <small>{t.endDate}: {activeMembership.end_date}</small>}
                <button className="text-button" type="button" onClick={() => props.onNavigate("memberships")}>{t.membershipHistory}<span aria-hidden="true">↗</span></button>
              </> : <>
                <p>{t.membershipEmpty}</p>
                <button className="text-button" type="button" onClick={() => props.onNavigate("memberships")}>{t.viewPlans}<span aria-hidden="true">↗</span></button>
              </>}
            </article>
            <article className="dashboard-detail-card member-dashboard-summary-card">
              <div className="dashboard-detail-heading"><div><h3>{t.recentPayments}</h3><p>{t.paymentHistoryIntro}</p></div></div>
              {props.paymentHistoryLoading ? <div className="dashboard-mini-empty" role="status">{t.loading}</div> : recentPayments.length ? <div className="dashboard-recent-payments">
                {recentPayments.map((payment) => {
                  const status = payment.status === "paid" ? t.statusPaid
                    : payment.status === "refunded" ? t.statusRefunded
                      : payment.status === "failed" ? t.statusFailed
                      : payment.status === "pending" ? t.statusUnpaid : payment.status;
                  return <div className="dashboard-recent-payment" key={payment.id}>
                    <div><strong>{payment.membership_name || payment.class_title || t.notAvailable}</strong><small>{payment.payment_date ? formatLocalizedDate(new Date(payment.payment_date), props.language, { dateStyle: "medium" }) : t.notAvailable} · {payment.amount} {payment.currency}</small></div>
                    <span className={`payment-history-status status-${payment.status}`}>{status}</span>
                  </div>;
                })}
              </div> : <div className="dashboard-mini-empty">{t.noRecentPayments}</div>}
              <button className="text-button" type="button" onClick={() => props.onNavigate("payments")}>{t.paymentHistoryTitle}<span aria-hidden="true">↗</span></button>
            </article>
          </section>
          </>
        ) : (
          <section className="dashboard-detail-card staff-schedule" aria-labelledby="staff-schedule-title">
            <div className="dashboard-detail-heading">
              <div><h3 id="staff-schedule-title">{t.nextScheduledClasses}</h3><p>{t.dashboardClassesNote}</p></div>
              <button className="dashboard-discovery-link" type="button" onClick={() => props.onNavigate("classes")}>{t.browseClasses}<span aria-hidden="true">↗</span></button>
            </div>
            {props.classesLoading ? <div className="dashboard-mini-empty" role="status" aria-live="polite">{t.loading}</div> : upcomingClasses.length > 0 ? (
              <div className="staff-schedule-list">
                {upcomingClasses.map((gymClass) => (
                  <article className="staff-schedule-item" key={gymClass.id}>
                    <time dateTime={gymClass.starts_at}>{formatClassTime(gymClass.starts_at, props.language)}</time>
                    <strong>{gymClass.title}</strong>
                    <span>{gymClass.trainer} · {gymClass.remaining_capacity} {t.spaces}</span>
                  </article>
                ))}
              </div>
            ) : props.classesError ? <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{props.classesError}<button className="text-button" type="button" onClick={props.onRetryClasses}>{t.retry}</button></div> : <div className="dashboard-mini-empty">{t.noScheduledClasses}</div>}
          </section>
        )}
      </div>
    );
  }

  const featuredClasses = props.classes
    .filter((gymClass) => Date.parse(gymClass.starts_at) >= Date.now())
    .sort((first, second) => Date.parse(first.starts_at) - Date.parse(second.starts_at))
    .slice(0, 3);
  const featuredTrainers = props.trainers.slice(0, 3);

  return (
    <div className="dashboard-page guest-dashboard">
      <section className="hero">
        <div className="hero-copy">
          <div className="eyebrow"><span className="eyebrow-line" />{t.eyebrow}</div>
          <h1>{t.titleLine1}<br />{t.titleLine2} <em>{t.titleAccent}</em></h1>
          <p className="hero-intro">{t.intro}</p>
          <div className="guest-actions">
            <button className="submit-button" type="button" onClick={() => props.onNavigate("classes")}>{t.exploreClasses}<span aria-hidden="true">↗</span></button>
          </div>
          <div className="hero-note"><span className="note-spark">✳</span><span>01 / {t.heroNote}</span></div>
        </div>
        <div className="hero-image" role="img" aria-label={t.heroImageAlt}>
          <div className="image-caption"><span className="caption-dot" /> {t.heroImageCaption}</div>
          <div className="hero-sticker"><span className="sticker-top">{t.stickerTop}</span><span className="sticker-mark">↗</span><span className="sticker-bottom">{t.stickerBottom}</span></div>
        </div>
        <div className="hero-index">{t.heroIndex}</div>
      </section>

      <section className="guest-discovery" aria-label={t.guestPreviewTitle}>
        <div className="guest-discovery-panel">
          <div className="guest-discovery-heading">
            <div><div className="section-kicker"><span>02</span> / {t.schedule}</div><h2>{t.guestClassesTitle}</h2><p>{t.guestClassesIntro}</p></div>
            <button className="guest-discovery-link" type="button" onClick={() => props.onNavigate("classes")}>{t.exploreClasses} ↗</button>
          </div>
          {props.classesLoading ? <div className="guest-empty" role="status" aria-live="polite">{t.loading}</div> : featuredClasses.length > 0 ? (
            <div className="guest-class-preview-list">
              {featuredClasses.map((gymClass) => (
                <article className="guest-class-preview" key={gymClass.id}>
                  <div><h3>{gymClass.title}</h3><p>{t.trainer}: {gymClass.trainer} · {gymClass.location || t.location}</p></div>
                  <time dateTime={gymClass.starts_at}>{formatClassTime(gymClass.starts_at, props.language)}</time>
                </article>
              ))}
            </div>
          ) : props.classesError ? <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{props.classesError}<button className="text-button" type="button" onClick={props.onRetryClasses}>{t.retry}</button></div> : <div className="guest-empty">{t.guestNoClasses}</div>}
        </div>
        <div className="guest-discovery-panel">
          <div className="guest-discovery-heading">
            <div><div className="section-kicker"><span>03</span> / {t.guestTrainersTitle}</div><h2>{t.guestTrainersTitle}</h2><p>{t.guestTrainersIntro}</p></div>
            <button className="guest-discovery-link" type="button" onClick={() => props.onNavigate("trainers")}>{t.trainerDirectory} ↗</button>
          </div>
          {props.trainersLoading ? <div className="guest-empty" role="status" aria-live="polite">{t.trainerLoading}</div> : featuredTrainers.length > 0 ? (
            <div className="guest-trainer-list">
              {featuredTrainers.map((trainer) => (
                <article className="guest-trainer-card" key={trainer.id}>
                  <span className="guest-trainer-mark" aria-hidden="true">{trainer.full_name.slice(0, 1).toUpperCase()}</span>
                  <div><h3>{trainer.full_name}</h3><p>{trainer.specialization} · {trainer.experience} {t.trainerExperienceSummary}</p>{trainer.description && <p>{trainer.description}</p>}</div>
                </article>
              ))}
            </div>
          ) : props.trainersError ? <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{props.trainersError}</div> : <div className="guest-empty">{t.guestNoTrainers}</div>}
        </div>
      </section>

      <div className="dashboard-account-grid">
        <section className="account-card" id="account-card">
          <div className="card-topline"><span>{props.authMode === "login" ? t.accountPrompt : t.join}</span></div>
          <h2>{props.authMode === "login" ? t.welcome : t.join}<br /><em>{t.joinSubtitle}</em></h2>
          <p className="account-subtext">{props.authMode === "login" ? t.accountPrompt : t.authRegisterPrompt}</p>
          <div className="auth-tabs">
            <button type="button" className={props.authMode === "login" ? "active" : ""} onClick={() => { props.onAuthModeChange("login"); props.onAuthErrorClear(); }}>{t.login}</button>
            <button type="button" className={props.authMode === "register" ? "active" : ""} onClick={() => { props.onAuthModeChange("register"); props.onAuthErrorClear(); }}>{t.register}</button>
          </div>
          {props.authError && <div className="message message-error auth-message" role="alert" aria-atomic="true"><span aria-hidden="true">!</span><span className="auth-message-text">{props.authError}</span><button type="button" onClick={props.onAuthErrorClear} aria-label={t.dismissMessage}>×</button></div>}
          <form className="auth-form" onSubmit={props.onSubmitAuth}>
            {props.authMode === "register" && <label>{t.fullName}<input required minLength={2} maxLength={100} value={props.authName} onChange={(event) => props.onAuthNameChange(event.target.value)} placeholder={t.yourName} autoComplete="name" /></label>}
            <label>{props.authMode === "login" ? t.loginIdentifier : t.email}<input required type={props.authMode === "login" ? "text" : "email"} maxLength={150} value={props.authEmail} onChange={(event) => props.onAuthEmailChange(event.target.value)} placeholder={props.authMode === "login" ? undefined : "you@example.com"} autoComplete={props.authMode === "login" ? "username" : "email"} /></label>
            <label>{t.password}<input required minLength={props.authMode === "register" ? 10 : 1} maxLength={128} type="password" value={props.authPassword} onChange={(event) => props.onAuthPasswordChange(event.target.value)} autoComplete={props.authMode === "login" ? "current-password" : "new-password"} /></label>
            {props.authMode === "register" && <>
              <label>{t.dateOfBirth}<input required type="date" value={props.authDateOfBirth} onChange={(event) => props.onAuthDateOfBirthChange(event.target.value)} max={almatyDateKey(new Date())} autoComplete="bday" /></label>
              <label>{t.phoneNumber}<input type="tel" maxLength={30} value={props.authPhone} onChange={(event) => props.onAuthPhoneChange(event.target.value)} autoComplete="tel" /></label>
              <label>{t.gender}<select value={props.authGender} onChange={(event) => props.onAuthGenderChange(event.target.value)}><option value="">{t.genderOptional}</option><option value="female">{t.genderFemale}</option><option value="male">{t.genderMale}</option><option value="other">{t.genderOther}</option></select></label>
              <label className="consent-checkbox"><input type="checkbox" checked={props.authTermsAccepted} onChange={(event) => props.onAuthTermsAcceptedChange(event.target.checked)} required />{t.termsConsent}</label>
              <label className="consent-checkbox"><input type="checkbox" checked={props.authPrivacyAccepted} onChange={(event) => props.onAuthPrivacyAcceptedChange(event.target.checked)} required />{t.privacyConsent}</label>
              <label className="consent-checkbox"><input type="checkbox" checked={props.authMarketingOptIn} onChange={(event) => props.onAuthMarketingOptInChange(event.target.checked)} />{t.marketingConsent}</label>
              <span className="form-hint">{t.passwordHint}</span>
            </>}
            <button className="submit-button" type="submit" disabled={props.busy}>{props.busy ? "…" : props.authMode === "login" ? t.login : t.register}<span aria-hidden="true">↗</span></button>
          </form>
          {props.authMode === "login" && <button className="text-button recovery-link" type="button" onClick={() => props.onNavigate("recovery")}>{t.forgotPassword}</button>}
          <div className="secure-note">{t.privateDetails}</div>
          <div className="card-corner">FF / 01</div>
        </section>
        <aside className="quote-card"><span className="quote-mark">“</span><blockquote>{t.quote}</blockquote><div className="quote-credit"><span /> {t.quoteCredit}</div></aside>
      </div>
    </div>
  );
}
