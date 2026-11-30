import { useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { Language } from "./types";
import type { messages } from "./i18n";

type T = typeof messages.en;
function recoveryError(reason: unknown, t: T): string {
  if (!(reason instanceof ApiError)) return t.networkError;
  if (reason.message === "Use at least one letter and one number in your password.") return t.validationPassword;
  if (reason.message === "Recovery details could not be verified." || reason.message === "This recovery link is invalid or expired.") return t.recoveryInvalid;
  return t.errorGeneric;
}

const questions = ["first_school", "childhood_city", "favorite_teacher"] as const;

export default function PasswordRecoveryPage(props: { language: Language; t: T; onComplete: () => void }) {
  const [email, setEmail] = useState("");
  const [question, setQuestion] = useState<(typeof questions)[number]>(questions[0]);
  const [answer, setAnswer] = useState("");
  const [resetToken, setResetToken] = useState(() => {
    const value = new URLSearchParams(window.location.search).get("token") ?? "";
    if (value) window.history.replaceState({}, "", "/reset-password");
    return value;
  });
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const questionLabels: Record<(typeof questions)[number], string> = {
    first_school: props.t.questionFirstSchool,
    childhood_city: props.t.questionChildhoodCity,
    favorite_teacher: props.t.questionFavoriteTeacher,
  };
  async function requestEmail(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try { await api.requestPasswordReset(email); setNotice(props.t.recoveryGeneric); }
    catch (reason) { setError(recoveryError(reason, props.t)); }
    finally { setBusy(false); }
  }
  async function verifyAnswer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try { const result = await api.verifySecurityRecovery(email, question, answer); setResetToken(result.reset_token); setAnswer(""); setNotice(props.t.recoveryVerified); }
    catch (reason) { setError(recoveryError(reason, props.t)); }
    finally { setBusy(false); }
  }
  async function reset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(""); setNotice("");
    if (newPassword !== confirmPassword) { setError(props.t.passwordMismatch); return; }
    setBusy(true);
    try { await api.resetPassword(resetToken, newPassword); setNotice(props.t.passwordResetSuccess); setNewPassword(""); setConfirmPassword(""); setTimeout(props.onComplete, 1200); }
    catch (reason) { setError(recoveryError(reason, props.t)); }
    finally { setBusy(false); }
  }
  return <section className="recovery-page" aria-labelledby="recovery-title"><div className="page-section-heading"><div><div className="section-kicker">{props.t.securityTitle}</div><h2 id="recovery-title">{resetToken ? props.t.recoveryReset : props.t.recoveryEmailTitle}<span className="heading-period">.</span></h2><p>{props.t.recoveryIntro}</p></div></div>
    {error && <div className="message message-error" role="alert">{error}</div>}{notice && <div className="message message-success" role="status">{notice}</div>}
    {resetToken ? <form className="profile-page-card recovery-form" onSubmit={(event) => void reset(event)}>
      <label>{props.t.recoveryNewPassword}<input required type="password" minLength={10} maxLength={128} autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} disabled={busy} /></label>
      <label>{props.t.confirmNewPassword}<input required type="password" minLength={10} maxLength={128} autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} disabled={busy} /></label>
      <button className="submit-button" disabled={busy}>{busy ? props.t.saving : props.t.recoveryReset}</button>
    </form> : <div className="recovery-card-grid">
      <form className="profile-page-card recovery-form" onSubmit={(event) => void requestEmail(event)}><h3>{props.t.recoveryEmailTitle}</h3><label>{props.t.recoveryEmail}<input type="email" required maxLength={150} autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} disabled={busy} /></label><button className="submit-button" disabled={busy}>{busy ? props.t.saving : props.t.recoverySend}</button><small>{props.t.recoveryEmailConfigured}</small></form>
      <form className="profile-page-card recovery-form" onSubmit={(event) => void verifyAnswer(event)}><h3>{props.t.recoverySecurityTitle}</h3><label>{props.t.recoveryEmail}<input type="email" required maxLength={150} value={email} onChange={(event) => setEmail(event.target.value)} disabled={busy} /></label><label>{props.t.recoveryQuestion}<select value={question} onChange={(event) => setQuestion(event.target.value as typeof questions[number])} disabled={busy}>{questions.map((key) => <option value={key} key={key}>{questionLabels[key]}</option>)}</select></label><label>{props.t.recoveryAnswer}<input type="password" autoComplete="off" required minLength={2} maxLength={200} value={answer} onChange={(event) => setAnswer(event.target.value)} disabled={busy} /></label><button className="outline-button" disabled={busy}>{busy ? props.t.saving : props.t.verifyRecovery}</button></form>
    </div>}
    <button className="text-button recovery-back" type="button" onClick={props.onComplete}>{props.t.login}</button>
  </section>;
}
