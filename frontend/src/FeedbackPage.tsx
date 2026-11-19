import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { FeedbackCategory, FeedbackResult, Language } from "./types";
import type { messages } from "./i18n";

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
}) {
  const [category, setCategory] = useState<FeedbackCategory>("class");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submissions, setSubmissions] = useState<FeedbackResult[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    api.myFeedback(props.token).then((items) => {
      if (active) setSubmissions(items);
    }).catch((reason) => {
      if (active) setError(localizedFeedbackError(reason, props.t, props.language));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [props.token, props.t.errorGeneric]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const submitted = await api.submitFeedback(props.token, { category, subject: subject.trim(), message: message.trim() });
      setSubmissions((current) => [submitted, ...current]);
      setSubject("");
      setMessage("");
      setNotice(props.t.feedbackSuccess);
    } catch (reason) {
      setError(localizedFeedbackError(reason, props.t, props.language));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="feedback-page" aria-labelledby="feedback-page-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker"><span>06</span> / {props.t.support}</div>
          <h2 id="feedback-page-title">{props.t.feedbackTitle}<span className="heading-period">.</span></h2>
          <p>{props.t.feedbackIntro}</p>
        </div>
      </div>
      <form className="feedback-form profile-page-card" onSubmit={(event) => void submit(event)}>
        {error && <div className="message message-error" role="alert" aria-live="assertive">{error}</div>}
        {notice && <div className="message message-success" role="status" aria-live="polite">{notice}</div>}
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
          {busy ? props.t.saving : props.t.feedbackSubmit}<span aria-hidden="true">↗</span>
        </button>
      </form>
      <section className="feedback-history" aria-labelledby="feedback-history-title">
        <h3 id="feedback-history-title">{props.t.feedbackMySubmissions}</h3>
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
                <div><strong>{item.subject}</strong><span>{categoryLabel} · {new Intl.DateTimeFormat(props.language === "en" ? "en-US" : props.language === "ru" ? "ru-RU" : "kk-KZ", { dateStyle: "medium" }).format(new Date(item.created_at))}</span></div>
                <span className="feedback-status">{status}</span>
                <p>{item.message}</p>
              </article>;
            })}</div>}
      </section>
    </section>
  );
}
