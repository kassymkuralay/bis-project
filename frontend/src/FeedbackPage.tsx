import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { AdminFeedbackResult, FeedbackCategory, Language } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import ActionIcon from "./ActionIcon";

type Translations = typeof messages.en;

function localizedFeedbackError(reason: unknown, t: Translations, language: Language) {
  if (!(reason instanceof ApiError)) return t.networkError;
  if (reason.message === "This feature is unavailable until its approved additive database migration is applied.") return t.featureMigrationRequired;
  if (reason.message === "Sign in to continue.") return t.errorSignInToContinue;
  if (reason.message === "Your session has expired. Please sign in again.") return t.errorSessionExpired;
  return language === "en" ? reason.message : t.errorGeneric;
}

export default function FeedbackPage(props: {
  token: string;
  language: Language;
  t: Translations;
  manager: boolean;
}) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const languageRef = useRef(props.language);
  languageRef.current = props.language;
  const [category, setCategory] = useState<FeedbackCategory>("class");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submissions, setSubmissions] = useState<AdminFeedbackResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusBusyId, setStatusBusyId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    const request = props.manager
      ? api.adminFeedback(props.token)
      : api.myFeedback(props.token).then((items) => items.map((item) => ({ ...item, user_id: 0, user_name: "", user_email: "" })));
    request.then((items) => {
      if (active) setSubmissions(items);
    }).catch((reason) => {
      if (active) setError(localizedFeedbackError(reason, translationsRef.current, languageRef.current));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [props.token, props.manager]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const submitted = await api.submitFeedback(props.token, { category, subject: subject.trim(), message: message.trim() });
      if (props.manager) {
        void api.adminFeedback(props.token).then(setSubmissions).catch(() => {
          setSubmissions((current) => [{ ...submitted, user_id: 0, user_name: "", user_email: "" }, ...current]);
        });
      } else {
        setSubmissions((current) => [{ ...submitted, user_id: 0, user_name: "", user_email: "" }, ...current]);
      }
      setSubject("");
      setMessage("");
      setNotice(props.t.feedbackSuccess);
    } catch (reason) {
      setError(localizedFeedbackError(reason, props.t, props.language));
    } finally {
      setBusy(false);
    }
  }

  async function changeStatus(item: AdminFeedbackResult, status: "new" | "reviewed" | "resolved") {
    setStatusBusyId(item.id);
    setError("");
    setNotice("");
    try {
      const updated = await api.updateFeedbackStatus(props.token, item.id, status);
      setSubmissions((current) => current.map((entry) => entry.id === updated.id ? updated : entry));
      setNotice(props.t.feedbackStatusSaved);
    } catch (reason) {
      setError(localizedFeedbackError(reason, props.t, props.language));
    } finally {
      setStatusBusyId(null);
    }
  }

  return (
    <section className="feedback-page" aria-labelledby="feedback-page-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker">{props.manager ? props.t.feedbackInboxTitle : props.t.support}</div>
          <h2 id="feedback-page-title">{props.manager ? props.t.feedbackInboxTitle : props.t.feedbackTitle}<span className="heading-period">.</span></h2>
          <p>{props.manager ? props.t.feedbackInboxIntro : props.t.feedbackIntro}</p>
        </div>
      </div>
      {error && <div className="message message-error" role="alert" aria-live="assertive">{error}</div>}
      {notice && <div className="message message-success" role="status" aria-live="polite">{notice}</div>}
      {!props.manager && <form className="feedback-form profile-page-card" onSubmit={(event) => void submit(event)}>
        <label>{props.t.feedbackCategory}
          <select value={category} onChange={(event) => setCategory(event.target.value as FeedbackCategory)} disabled={busy}>
            <option value="class">{props.t.feedbackClass}</option>
            <option value="payment">{props.t.feedbackPayment}</option>
            <option value="account">{props.t.feedbackAccount}</option>
            <option value="technical">{props.t.feedbackTechnical}</option>
            <option value="other">{props.t.feedbackOther}</option>
          </select>
        </label>
        <label>{props.t.feedbackSubject}
          <input required minLength={3} maxLength={120} value={subject} onChange={(event) => setSubject(event.target.value)} disabled={busy} />
        </label>
        <label>{props.t.feedbackMessage}
          <textarea required minLength={10} maxLength={5000} rows={6} value={message} onChange={(event) => setMessage(event.target.value)} disabled={busy} />
        </label>
        <button className="submit-button" type="submit" disabled={busy}>
          {busy ? props.t.saving : props.t.feedbackSubmit}<ActionIcon name="open" />
        </button>
      </form>}
      <section className="feedback-history" aria-labelledby={props.manager ? "feedback-page-title" : "feedback-history-title"}>
        {!props.manager && <h3 id="feedback-history-title">{props.t.feedbackMySubmissions}</h3>}
        {loading ? <div className="dashboard-empty" role="status">{props.t.feedbackLoading}</div>
          : submissions.length === 0 ? <div className="dashboard-empty">{props.t.feedbackEmpty}</div>
            : <div className="feedback-history-list">{submissions.map((item) => {
              const categoryLabel = item.category === "class" ? props.t.feedbackClass
                : item.category === "payment" ? props.t.feedbackPayment
                  : item.category === "account" ? props.t.feedbackAccount
                    : item.category === "technical" ? props.t.feedbackTechnical : props.t.feedbackOther;
              const status = item.status === "new" ? props.t.feedbackStatusNew
                : item.status === "reviewed" ? props.t.feedbackStatusReviewed
                  : item.status === "resolved" ? props.t.feedbackStatusResolved : item.status;
              return <article className="feedback-history-card" key={item.id}>
                <div><strong>{item.subject}</strong><span>{categoryLabel} · {formatLocalizedDate(new Date(item.created_at), props.language, { dateStyle: "medium" })}</span>
                  {props.manager && <span>{item.user_name}{item.user_email ? ` · ${item.user_email}` : ""}</span>}
                </div>
                {props.manager ? <label className="feedback-status-control"><span className="sr-only">{props.t.feedbackStatus}</span>
                  <select value={item.status} disabled={statusBusyId === item.id} onChange={(event) => void changeStatus(item, event.target.value as "new" | "reviewed" | "resolved")}>
                    <option value="new">{props.t.feedbackStatusNew}</option>
                    <option value="reviewed">{props.t.feedbackStatusReviewed}</option>
                    <option value="resolved">{props.t.feedbackStatusResolved}</option>
                  </select>
                </label> : <span className="feedback-status">{status}</span>}
                <p>{item.message}</p>
              </article>;
            })}</div>}
      </section>
    </section>
  );
}
