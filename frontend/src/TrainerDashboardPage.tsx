import { useCallback, useEffect, useRef, useState } from "react";
import type { Language, TrainerCheckInCode, TrainerClassSession, TrainerDashboard } from "./types";
import type { messages } from "./i18n";
import { api } from "./api";
import { formatLocalizedDate } from "./dateFormat";
import { attendanceTranslationKey, localizedAttendanceError, trainerSessionSummary } from "./trainerAttendance";

type Translations = typeof messages.en;

export default function TrainerDashboardPage(props: {
  token: string;
  language: Language;
  t: Translations;
  readOnly?: boolean;
  allowManualCorrections?: boolean;
  title?: string;
  intro?: string;
}) {
  const [data, setData] = useState<TrainerDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [codeByClass, setCodeByClass] = useState<Record<number, TrainerCheckInCode>>({});
  const [codeErrors, setCodeErrors] = useState<Record<number, string>>({});
  const [loadingCode, setLoadingCode] = useState<number | null>(null);
  const hasLoaded = useRef(false);
  const [markingBooking, setMarkingBooking] = useState<number | null>(null);
  const [markErrors, setMarkErrors] = useState<Record<number, string>>({});

  const load = useCallback(async () => {
    if (!hasLoaded.current) setLoading(true);
    setError("");
    try {
      setData(await api.trainerDashboard(props.token));
    } catch (reason) {
      setError(localizedAttendanceError(reason, props.t));
    } finally {
      hasLoaded.current = true;
      setLoading(false);
    }
  }, [props.token, props.t.trainerDashboardLoadError]);

  useEffect(() => {
    void load();
    // Refresh the window flags near class start without requiring a page reload.
    const timer = window.setInterval(() => void load(), 30_000);
    return () => window.clearInterval(timer);
  }, [load]);

  async function revealCode(session: TrainerClassSession) {
    setLoadingCode(session.class_id);
    setCodeErrors((current) => ({ ...current, [session.class_id]: "" }));
    try {
      const result = await api.trainerCheckInCode(props.token, session.class_id);
      setCodeByClass((current) => ({ ...current, [session.class_id]: result }));
    } catch (reason) {
      setCodeErrors((current) => ({
        ...current,
        [session.class_id]: localizedAttendanceError(reason, props.t),
      }));
    } finally {
      setLoadingCode(null);
    }
  }

  async function markAttendance(session: TrainerClassSession, bookingId: number, attended: boolean) {
    setMarkingBooking(bookingId);
    setMarkErrors((current) => ({ ...current, [session.class_id]: "" }));
    try {
      await api.markAttendance(props.token, session.class_id, bookingId, attended ? "attended" : "not_checked_in");
      await load();
    } catch (reason) {
      setMarkErrors((current) => ({
        ...current,
        [session.class_id]: localizedAttendanceError(reason, props.t),
      }));
    } finally {
      setMarkingBooking(null);
    }
  }

  const t = props.t;
  const sessions = [...(data?.upcoming_classes ?? []), ...(data?.past_classes ?? [])];
  return (
    <section className="trainer-dashboard" aria-labelledby="trainer-dashboard-title">
      <div className="dashboard-heading">
        <div>
          <div className="section-kicker">{t.roleTrainer}</div>
          <h2 id="trainer-dashboard-title">{props.title ?? t.trainerDashboardTitle}<span className="heading-period">.</span></h2>
          <p>{props.intro ?? t.trainerDashboardIntro}</p>
        </div>
      </div>

      {error && <div className="message message-error" role="alert" aria-atomic="true">
        <span aria-hidden="true">!</span>{error}
        <button type="button" className="text-button" onClick={() => void load()}>{t.retry}</button>
      </div>}

      {loading ? <div className="dashboard-empty" role="status" aria-live="polite">{t.loading}</div> : error ? null : sessions.length === 0 ? (
        <div className="dashboard-empty trainer-empty-state" role="status">
          <strong>{t.trainerNoClasses}</strong><span>{t.trainerNoClassesHint}</span>
        </div>
      ) : (
        <div className="trainer-class-groups">
          <TrainerClassGroup
            title={t.trainerUpcomingClasses}
            empty={t.trainerNoUpcomingClasses}
            sessions={data?.upcoming_classes ?? []}
            language={props.language}
            t={t}
            codeByClass={codeByClass}
            codeErrors={codeErrors}
            loadingCode={loadingCode}
            readOnly={props.readOnly ?? false}
            allowManualCorrections={props.allowManualCorrections ?? false}
            onRevealCode={(session) => void revealCode(session)}
            markingBooking={markingBooking}
            markErrors={markErrors}
            onMark={(session, bookingId, attended) => void markAttendance(session, bookingId, attended)}
          />
          <TrainerClassGroup
            title={t.trainerPastClasses}
            empty={t.trainerNoPastClasses}
            sessions={data?.past_classes ?? []}
            language={props.language}
            t={t}
            codeByClass={codeByClass}
            codeErrors={codeErrors}
            loadingCode={loadingCode}
            readOnly={props.readOnly ?? false}
            allowManualCorrections={props.allowManualCorrections ?? false}
            onRevealCode={(session) => void revealCode(session)}
            markingBooking={markingBooking}
            markErrors={markErrors}
            onMark={(session, bookingId, attended) => void markAttendance(session, bookingId, attended)}
          />
        </div>
      )}
    </section>
  );
}

function TrainerClassGroup(props: {
  title: string;
  empty: string;
  sessions: TrainerClassSession[];
  language: Language;
  t: Translations;
  codeByClass: Record<number, TrainerCheckInCode>;
  codeErrors: Record<number, string>;
  loadingCode: number | null;
  readOnly: boolean;
  allowManualCorrections: boolean;
  onRevealCode: (session: TrainerClassSession) => void;
  markingBooking: number | null;
  markErrors: Record<number, string>;
  onMark: (session: TrainerClassSession, bookingId: number, attended: boolean) => void;
}) {
  return <section className="trainer-session-group" aria-label={props.title}>
    <div className="dashboard-detail-heading"><div><h3>{props.title}</h3></div><span className="dashboard-mini-count">{String(props.sessions.length).padStart(2, "0")}</span></div>
    {props.sessions.length === 0 ? <div className="dashboard-mini-empty">{props.empty}</div> : (
      <div className="trainer-session-list">
        {props.sessions.map((session) => <TrainerSessionCard key={session.class_id} {...props} session={session} />)}
      </div>
    )}
  </section>;
}

function TrainerSessionCard(props: {
  session: TrainerClassSession;
  language: Language;
  t: Translations;
  codeByClass: Record<number, TrainerCheckInCode>;
  codeErrors: Record<number, string>;
  loadingCode: number | null;
  readOnly: boolean;
  allowManualCorrections: boolean;
  onRevealCode: (session: TrainerClassSession) => void;
  markingBooking: number | null;
  markErrors: Record<number, string>;
  onMark: (session: TrainerClassSession, bookingId: number, attended: boolean) => void;
}) {
  const { session, language, t } = props;
  const start = new Date(session.starts_at);
  const end = session.ends_at ? new Date(session.ends_at) : null;
  const code = props.codeByClass[session.class_id];
  const summary = trainerSessionSummary(session);
  return <article className="trainer-session-card">
    <div className="trainer-session-main">
      <div className="section-kicker"><span>{formatLocalizedDate(start, language, { weekday: "short", month: "short", day: "numeric" })}</span> / {formatLocalizedDate(start, language, { hour: "2-digit", minute: "2-digit" })}{end && `–${formatLocalizedDate(end, language, { hour: "2-digit", minute: "2-digit" })}`}</div>
      <h4>{session.class_name}</h4>
      <p className="trainer-session-branch">{session.branch_name || t.notAvailable}</p>
      <div className="trainer-session-stats">
        <span><strong>{t.trainerParticipants}:</strong> {summary.booked}</span>
        <span><strong>{t.availableSeats}:</strong> {summary.available}</span>
        <span><strong>{t.attendanceAttended}:</strong> {summary.attended}</span>
      </div>
    </div>
    {!props.readOnly && session.can_view_check_in_code && <div className="trainer-code-panel">
      {code ? <div className="trainer-checkin-code" aria-live="polite"><span>{t.checkInCode}</span><strong>{code.code}</strong><small>{t.checkInCodeExpires}: {formatLocalizedDate(new Date(code.expires_at), language, { hour: "2-digit", minute: "2-digit" })}</small></div> : <button className="outline-button" type="button" disabled={props.loadingCode === session.class_id} onClick={() => props.onRevealCode(session)}>{props.loadingCode === session.class_id ? t.loading : t.showCheckInCode}</button>}
      {props.codeErrors[session.class_id] && <div className="message message-error" role="alert">{props.codeErrors[session.class_id]}</div>}
    </div>}
    <div className="trainer-participants">
      <h5>{t.trainerParticipants}</h5>
      {session.participants.length === 0 ? <p className="dashboard-mini-empty">{t.trainerNoParticipants}</p> : <ul>
        {session.participants.map((participant) => <li key={participant.booking_id}>
          <span>{participant.member_name}</span>
          <span className={`attendance-status attendance-${participant.status}`}>{t[attendanceTranslationKey(participant.status)]}</span>
          {!props.readOnly && props.allowManualCorrections && session.can_mark_attendance && <button
            className="outline-button"
            type="button"
            disabled={props.markingBooking !== null}
            aria-label={`${participant.status === "attended" ? t.undoAttendance : t.markAttended}: ${participant.member_name}`}
            onClick={() => props.onMark(session, participant.booking_id, participant.status !== "attended")}
          >{participant.status === "attended" ? t.undoAttendance : t.markAttended}</button>}
        </li>)}
      </ul>}
      {props.allowManualCorrections && !props.readOnly && !session.can_mark_attendance && session.participants.length > 0 && <p className="dashboard-mini-empty">{t.markAttendanceLater}</p>}
      {props.markErrors[session.class_id] && <div className="message message-error" role="alert">{props.markErrors[session.class_id]}</div>}
    </div>
  </article>;
}
