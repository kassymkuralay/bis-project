import { useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { Language } from "./types";
import type { messages } from "./i18n";
import ActionIcon from "./ActionIcon";

type T = typeof messages.en;
const options = ["first_school", "childhood_city", "favorite_teacher"] as const;

export default function SecurityQuestionSection(props: { token: string; language: Language; t: T }) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [question, setQuestion] = useState<(typeof options)[number]>(options[0]);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const labels: Record<(typeof options)[number], string> = { first_school: props.t.questionFirstSchool, childhood_city: props.t.questionChildhoodCity, favorite_teacher: props.t.questionFavoriteTeacher };
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try { await api.setSecurityQuestion(props.token, currentPassword, question, answer); setCurrentPassword(""); setAnswer(""); setNotice(props.t.recoveryQuestionSaved); }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : props.t.networkError); }
    finally { setBusy(false); }
  }
  return <section className="profile-page-card security-question-section" aria-labelledby="recovery-question-title"><h2 id="recovery-question-title">{props.t.securityQuestion}</h2><p>{props.t.securityQuestionIntro}</p>
    {error && <div className="message message-error" role="alert">{error}</div>}{notice && <div className="message message-success" role="status">{notice}</div>}
    <form className="profile-edit-form" onSubmit={(event) => void save(event)}>
      <label>{props.t.currentPassword}<input type="password" autoComplete="current-password" required maxLength={128} value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} disabled={busy} /></label>
      <label>{props.t.securityQuestion}<select value={question} onChange={(event) => setQuestion(event.target.value as typeof options[number])} disabled={busy}>{options.map((key) => <option key={key} value={key}>{labels[key]}</option>)}</select></label>
      <label>{props.t.securityAnswer}<input type="password" autoComplete="off" required minLength={2} maxLength={200} value={answer} onChange={(event) => setAnswer(event.target.value)} disabled={busy} /></label>
      <button className="submit-button" type="submit" disabled={busy}>{busy ? props.t.saving : props.t.saveRecoveryQuestion}<ActionIcon name="open" /></button>
    </form>
  </section>;
}
