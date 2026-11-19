import type { Booking, Language } from "./types";
import type { messages } from "./i18n";

type Translations = typeof messages.en;

interface MemberBookingsPageProps {
  bookings: Booking[];
  totalCount: number;
  loading: boolean;
  busy: boolean;
  language: Language;
  t: Translations;
  error: string;
  notice: string;
  onClearError: () => void;
  onClearNotice: () => void;
  onBrowseClasses: () => void;
  onCancel: (booking: Booking) => void;
}

function locale(language: Language): string {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

export default function MemberBookingsPage(props: MemberBookingsPageProps) {
  const { t } = props;
  return (
    <section className="member-dashboard bookings-page" aria-labelledby="bookings-title">
      <div className="dashboard-heading">
        <div>
          <div className="section-kicker"><span>01</span> / {t.myBookings}</div>
          <h2 id="bookings-title">{t.myBookings}<span className="heading-period">.</span></h2>
          <p>{t.dashboardIntro}</p>
        </div>
        <button className="outline-button dashboard-schedule-link" type="button" onClick={props.onBrowseClasses}>{t.browseClasses}<span aria-hidden="true">↗</span></button>
      </div>

      <div className="dashboard-stats">
        <article className="dashboard-stat"><span>{t.totalBookings}</span><strong>{props.totalCount}</strong><small>{t.activeBookingsNote}</small></article>
        <article className="dashboard-stat dashboard-stat-light"><span>{t.upcomingClasses}</span><strong>{props.bookings.length}</strong><small>{t.upcomingCountNote}</small></article>
      </div>

      {props.error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{props.error}<button type="button" onClick={props.onClearError} aria-label={t.dismissMessage}>×</button></div>}
      {props.notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{props.notice}<button type="button" onClick={props.onClearNotice} aria-label={t.dismissMessage}>×</button></div>}

      <div className="dashboard-list-heading">
        <div><h3>{t.upcomingClasses}</h3><p>{t.upcomingListNote}</p></div>
        <span className="dashboard-list-count">{String(props.bookings.length).padStart(2, "0")}</span>
      </div>
      {props.loading ? (
        <div className="dashboard-empty" role="status" aria-live="polite">{t.loading}</div>
      ) : props.bookings.length > 0 ? (
        <div className="dashboard-booking-list">
          {props.bookings.map((booking) => <BookingCard key={booking.id} booking={booking} language={props.language} t={t} busy={props.busy} onCancel={() => props.onCancel(booking)} />)}
        </div>
      ) : (
        <div className="dashboard-empty">
          <span className="empty-symbol" aria-hidden="true">✳</span>
          <strong>{props.totalCount === 0 ? t.noBookings : t.noUpcomingBookings}</strong>
          <span>{props.totalCount === 0 ? t.noBookingsHint : t.noUpcomingHint}</span>
          <button className="dashboard-empty-link" type="button" onClick={props.onBrowseClasses}>{t.browseClasses}<span aria-hidden="true">↗</span></button>
        </div>
      )}
    </section>
  );
}

export function BookingCard(props: {
  booking: Booking;
  language: Language;
  t: Translations;
  busy: boolean;
  onCancel?: () => void;
  kicker?: string;
}) {
  const { booking, language, t } = props;
  const gymClass = booking.gym_class;
  const start = new Date(gymClass.starts_at);
  const date = new Intl.DateTimeFormat(locale(language), { weekday: "short", month: "short", day: "numeric", year: "numeric" }).format(start);
  const time = new Intl.DateTimeFormat(locale(language), { hour: "2-digit", minute: "2-digit" }).format(start);
  return (
    <article className="dashboard-booking">
      <div className="dashboard-booking-mark" aria-hidden="true">✳</div>
      <div className="dashboard-booking-main">
        <div className="dashboard-booking-kicker">{props.kicker ?? t.upcomingClasses}</div>
        <h4>{gymClass.title}</h4>
        <div className="dashboard-booking-facts">
          <span><strong>{t.trainer}:</strong> {gymClass.trainer}</span>
          <span><strong>{t.startTime}:</strong> <time dateTime={gymClass.starts_at}>{date} · {time}</time></span>
          <span><strong>{t.location}:</strong> {gymClass.location || t.location}</span>
        </div>
      </div>
      <div className="dashboard-booking-actions">
        <span className="dashboard-booking-status"><span aria-hidden="true" />{booking.status === "booked" ? t.statusBooked : booking.status === "cancelled" ? t.statusCancelled : t.statusUnknown}</span>
        {props.onCancel && <button className="book-button is-booked dashboard-cancel-button" type="button" onClick={props.onCancel} disabled={props.busy} aria-label={t.cancel + ": " + gymClass.title}>{t.cancel}<span aria-hidden="true">×</span></button>}
      </div>
    </article>
  );
}
