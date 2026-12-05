import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { Booking, BookingHistoryItem, Language } from "./types";
import type { MemberAttendance } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import { canCancelBooking, classCompletionTimestamp } from "./bookingRules";
import { api } from "./api";
import { attendanceTranslationKey, localizedAttendanceError, memberCanCheckIn } from "./trainerAttendance";
import ClassArtwork from "./ClassArtwork";
import ActionIcon from "./ActionIcon";

type Translations = typeof messages.en;
type BookingTab = "upcoming" | "completed" | "cancelled";

interface MemberBookingsPageProps {
  token: string;
  bookings: Booking[];
  historyBookings: BookingHistoryItem[];
  historyError: string;
  historyLoading: boolean;
  loading: boolean;
  busy: boolean;
  language: Language;
  t: Translations;
  error: string;
  notice: string;
  onClearError: () => void;
  onClearNotice: () => void;
  onBrowseClasses: () => void;
  onRetry: () => void;
  onCancel: (booking: Booking) => void;
}

function startTime(booking: Booking) {
  const value = Date.parse(booking.gym_class.starts_at);
  return Number.isFinite(value) ? value : 0;
}

function completionTime(booking: Booking) {
  return classCompletionTimestamp(booking.gym_class.starts_at, booking.gym_class.ends_at) ?? 0;
}

function latestHistoryByBooking(history: BookingHistoryItem[]) {
  const ordered = [...history].sort((first, second) => {
    const firstTime = Date.parse(first.created_at ?? "") || 0;
    const secondTime = Date.parse(second.created_at ?? "") || 0;
    return secondTime - firstTime || second.id - first.id;
  });
  const latest = new Map<number, BookingHistoryItem>();
  for (const item of ordered) if (!latest.has(item.booking_id)) latest.set(item.booking_id, item);
  return [...latest.values()];
}

export default function MemberBookingsPage(props: MemberBookingsPageProps) {
  const { t } = props;
  const [activeTab, setActiveTab] = useState<BookingTab>("upcoming");
  const [attendance, setAttendance] = useState<MemberAttendance[]>([]);
  const [attendanceLoading, setAttendanceLoading] = useState(true);
  const [attendanceError, setAttendanceError] = useState("");
  const [checkInCodes, setCheckInCodes] = useState<Record<number, string>>({});
  const [checkInErrors, setCheckInErrors] = useState<Record<number, string>>({});
  const [checkInSuccess, setCheckInSuccess] = useState<Record<number, string>>({});
  const [checkingIn, setCheckingIn] = useState<number | null>(null);
  const [attendanceReload, setAttendanceReload] = useState(0);
  const [bookingClock, setBookingClock] = useState(Date.now);
  const attendanceLoaded = useRef(false);
  const loadAttendance = useCallback(async () => {
    if (!attendanceLoaded.current) setAttendanceLoading(true);
    setAttendanceError("");
    try {
      setAttendance(await api.memberAttendance(props.token));
    } catch (reason) {
      setAttendanceError(localizedAttendanceError(reason, props.t));
    } finally {
      attendanceLoaded.current = true;
      setAttendanceLoading(false);
    }
  }, [props.token, props.t]);
  useEffect(() => {
    void loadAttendance();
    const timer = window.setInterval(() => void loadAttendance(), 30_000);
    return () => window.clearInterval(timer);
  }, [loadAttendance, attendanceReload]);
  useEffect(() => {
    const nextCompletion = props.bookings
      .map((booking) => completionTime(booking))
      .filter((completion) => completion > bookingClock)
      .sort((first, second) => first - second)[0];
    if (nextCompletion === undefined) return;
    const timer = window.setTimeout(
      () => setBookingClock(Date.now()),
      Math.max(1, nextCompletion - Date.now() + 1),
    );
    return () => window.clearTimeout(timer);
  }, [props.bookings, bookingClock]);
  async function submitCheckIn(event: FormEvent<HTMLFormElement>, item: MemberAttendance) {
    event.preventDefault();
    const code = checkInCodes[item.booking_id] ?? "";
    if (!/^\d{6}$/.test(code)) {
      setCheckInErrors((current) => ({ ...current, [item.booking_id]: t.checkInEnterCode }));
      return;
    }
    setCheckingIn(item.booking_id);
    setCheckInErrors((current) => ({ ...current, [item.booking_id]: "" }));
    setCheckInSuccess((current) => ({ ...current, [item.booking_id]: "" }));
    try {
      await api.checkInBooking(props.token, item.booking_id, code);
      setCheckInCodes((current) => ({ ...current, [item.booking_id]: "" }));
      setCheckInSuccess((current) => ({ ...current, [item.booking_id]: t.checkInSuccess }));
      setAttendanceReload((value) => value + 1);
    } catch (reason) {
      setCheckInErrors((current) => ({ ...current, [item.booking_id]: localizedAttendanceError(reason, t) }));
    } finally {
      setCheckingIn(null);
    }
  }
  const activeIds = useMemo(() => new Set(props.bookings.map((booking) => booking.id)), [props.bookings]);
  const latestHistory = useMemo(() => latestHistoryByBooking(props.historyBookings), [props.historyBookings]);
  const now = bookingClock;
  const upcoming = props.bookings.filter((booking) => booking.status !== "cancelled" && completionTime(booking) > now).sort((a, b) => startTime(a) - startTime(b));
  const completed = [
    ...props.bookings.filter((booking) => booking.status !== "cancelled" && completionTime(booking) <= now),
    ...latestHistory.filter((booking) => !activeIds.has(booking.booking_id) && ["booked", "confirmed"].includes(booking.status) && completionTime(booking) <= now),
  ].sort((a, b) => startTime(b) - startTime(a));
  const cancelled = latestHistory.filter((booking) => !activeIds.has(booking.booking_id) && booking.status === "cancelled").sort((a, b) => startTime(b) - startTime(a));
  const bookingTotal = new Set([...props.bookings.map((booking) => booking.id), ...props.historyBookings.map((booking) => booking.booking_id)]).size;
  const tabs: { key: BookingTab; label: string; count: number }[] = [
    { key: "upcoming", label: t.bookingTabUpcoming, count: upcoming.length },
    { key: "completed", label: t.bookingTabCompleted, count: completed.length },
    { key: "cancelled", label: t.bookingTabCancelled, count: cancelled.length },
  ];

  return (
    <section className="member-dashboard bookings-page" aria-labelledby="bookings-title">
      <div className="dashboard-heading">
        <div>
          <div className="section-kicker">{t.myBookings}</div>
          <h2 id="bookings-title">{t.myBookings}<span className="heading-period">.</span></h2>
          <p>{t.bookingManagementIntro}</p>
        </div>
        <button className="outline-button dashboard-schedule-link" type="button" onClick={props.onBrowseClasses}>{t.browseClasses}<ActionIcon name="open" /></button>
      </div>

      <div className="dashboard-stats">
        <article className="dashboard-stat"><span>{t.totalBookings}</span><strong>{bookingTotal}</strong><small>{t.bookingRecordsNote}</small></article>
        <article className="dashboard-stat dashboard-stat-light"><span>{t.upcomingClasses}</span><strong>{upcoming.length}</strong><small>{t.upcomingCountNote}</small></article>
      </div>

      <section className="attendance-history-card" aria-labelledby="member-attendance-title">
        <div className="dashboard-detail-heading"><div><h3 id="member-attendance-title">{t.memberAttendanceTitle}</h3><p>{t.memberAttendanceIntro}</p></div></div>
        {attendanceLoading ? <div className="dashboard-mini-empty" role="status" aria-live="polite">{t.loading}</div> : attendanceError ? <div className="message message-error" role="alert">{attendanceError}<button type="button" className="text-button" onClick={() => setAttendanceReload((value) => value + 1)}>{t.retry}</button></div> : attendance.length === 0 ? <div className="dashboard-mini-empty">{t.memberAttendanceEmpty}</div> : <div className="member-attendance-list">
          {attendance.map((item) => {
            const start = new Date(item.starts_at);
            return <article className="member-attendance-row" key={item.booking_id}>
              <div><strong>{item.class_name}</strong><span>{formatLocalizedDate(start, props.language, { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })} · {item.branch_name || t.notAvailable}</span></div>
              <span className={`attendance-status attendance-${item.status}`}>{t[attendanceTranslationKey(item.status)]}</span>
              {memberCanCheckIn(item) && <form className="member-checkin-form" onSubmit={(event) => void submitCheckIn(event, item)}>
                <label>{t.checkInCode}<input inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}" value={checkInCodes[item.booking_id] ?? ""} onChange={(event) => setCheckInCodes((current) => ({ ...current, [item.booking_id]: event.target.value.replace(/\D/g, "").slice(0, 6) }))} /></label>
                <button className="outline-button" type="submit" disabled={checkingIn === item.booking_id || (checkInCodes[item.booking_id] ?? "").length !== 6}>{checkingIn === item.booking_id ? t.loading : t.checkInButton}</button>
                {checkInErrors[item.booking_id] && <span className="message message-error" role="alert">{checkInErrors[item.booking_id]}</span>}
                {checkInSuccess[item.booking_id] && <span className="message message-success" role="status" aria-live="polite">{checkInSuccess[item.booking_id]}</span>}
              </form>}
            </article>;
          })}
        </div>}
      </section>

      {props.error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{props.error}<button type="button" className="text-button" onClick={props.onRetry}>{t.retry}</button><button type="button" onClick={props.onClearError} aria-label={t.dismissMessage}>×</button></div>}
      {props.notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><ActionIcon name="check" />{props.notice}<button type="button" onClick={props.onClearNotice} aria-label={t.dismissMessage}>×</button></div>}

      <div className="booking-tabs" role="tablist" aria-label={t.myBookings}>
        {tabs.map((tab) => <button type="button" role="tab" key={tab.key} aria-selected={activeTab === tab.key} className={activeTab === tab.key ? "active" : ""} onClick={() => setActiveTab(tab.key)}>
          <span>{tab.label}</span><span className="booking-tab-count">{tab.count}</span>
        </button>)}
      </div>

      {props.loading ? <div className="dashboard-empty" role="status" aria-live="polite">{t.loading}</div> : (
        <section className="booking-tab-panel" role="tabpanel" aria-label={tabs.find((tab) => tab.key === activeTab)?.label}>
          {activeTab === "upcoming" && (upcoming.length ? <div className="dashboard-booking-list">
            {upcoming.map((booking) => <BookingCard key={booking.id} booking={booking} language={props.language} t={t} busy={props.busy} onCancel={canCancelBooking(booking.gym_class.starts_at, now) ? () => props.onCancel(booking) : undefined} />)}
          </div> : <div className="dashboard-empty"><strong>{t.noUpcomingBookings}</strong><span>{bookingTotal === 0 ? t.noBookingsHint : t.noUpcomingHint}</span><button className="dashboard-empty-link" type="button" onClick={props.onBrowseClasses}>{t.browseClasses}<ActionIcon name="open" /></button></div>)}

          {activeTab === "completed" && (props.historyLoading ? <div className="dashboard-empty" role="status">{t.loading}</div> : props.historyError ? <div className="message message-error" role="alert">{props.historyError}<button type="button" className="text-button" onClick={props.onRetry}>{t.retry}</button></div> : completed.length ? <div className="dashboard-booking-list">
            {completed.map((booking) => <BookingCard key={`${booking.id}-${"booking_id" in booking ? booking.booking_id : "current"}`} booking={booking} language={props.language} t={t} busy={props.busy} kicker={t.statusCompleted} />)}
          </div> : <div className="dashboard-empty"><strong>{t.noCompletedBookings}</strong><span>{t.completedBookingsHint}</span></div>)}

          {activeTab === "cancelled" && (props.historyLoading ? <div className="dashboard-empty" role="status">{t.loading}</div> : props.historyError ? <div className="message message-error" role="alert">{props.historyError}<button type="button" className="text-button" onClick={props.onRetry}>{t.retry}</button></div> : cancelled.length ? <div className="dashboard-booking-list">
            {cancelled.map((booking) => <BookingCard key={booking.id} booking={booking} language={props.language} t={t} busy={props.busy} kicker={t.statusCancelled} />)}
          </div> : <div className="dashboard-empty"><strong>{t.noCancelledBookings}</strong><span>{t.cancelledBookingsHint}</span></div>)}
        </section>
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
  showArtwork?: boolean;
}) {
  const { booking, language, t } = props;
  const gymClass = booking.gym_class;
  const start = new Date(gymClass.starts_at);
  const date = Number.isNaN(start.getTime()) ? t.notAvailable : formatLocalizedDate(start, language, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  const time = Number.isNaN(start.getTime()) ? t.notAvailable : formatLocalizedDate(start, language, { hour: "2-digit", minute: "2-digit" });
  const status = booking.status === "booked" || booking.status === "confirmed" ? t.statusBooked : booking.status === "cancelled" ? t.statusCancelled : t.statusUnknown;
  return (
    <article className={`dashboard-booking${props.showArtwork ? " has-artwork" : ""}`}>
      <div className="dashboard-booking-mark" aria-hidden="true">{props.kicker === t.statusCompleted ? <ActionIcon name="check" /> : <span className="dashboard-booking-mark-dot" />}</div>
      {props.showArtwork && <ClassArtwork className="dashboard-booking-artwork" classType={gymClass.class_type} title={gymClass.title} />}
      <div className="dashboard-booking-main">
        <div className="dashboard-booking-kicker">{props.kicker ?? t.upcomingClasses}</div>
        <h4>{gymClass.title}</h4>
        <p className="dashboard-booking-type">{booking.booking_type === "membership"
          ? `${t.membershipIncludedClass}${booking.membership_name ? ` · ${booking.membership_name}` : ""}`
          : booking.booking_type === "guest_pass" ? t.guestPassBookingOption
          : booking.booking_type === "free" ? t.freeClassUseBooking : t.membershipSingleSessionTitle}</p>
        <div className="dashboard-booking-facts">
          <span><strong>{t.trainer}:</strong> {gymClass.trainer || t.notAvailable}</span>
          <span><strong>{t.dateAndTime}:</strong> <time dateTime={gymClass.starts_at}>{date} · {time}</time></span>
          <span><strong>{t.location}:</strong> {gymClass.branch_name || gymClass.location || t.notAvailable}</span>
        </div>
      </div>
      <div className="dashboard-booking-actions">
        <span className={`dashboard-booking-status ${booking.status === "cancelled" ? "is-cancelled" : ""}`}><span aria-hidden="true" />{status}</span>
        {props.onCancel && <button className="book-button is-booked dashboard-cancel-button" type="button" onClick={props.onCancel} disabled={props.busy} aria-label={t.cancel + ": " + gymClass.title}>{t.cancel}<span aria-hidden="true">×</span></button>}
      </div>
    </article>
  );
}
