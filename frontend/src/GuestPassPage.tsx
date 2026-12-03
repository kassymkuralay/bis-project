import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, api } from "./api";
import type { GuestPass, Language, Role } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import ActionIcon from "./ActionIcon";

type Translations = typeof messages.en;

function guestPassError(reason: unknown, t: Translations): string {
  if (!(reason instanceof ApiError)) return t.networkError;
  if (reason.message === "This feature is unavailable until its approved additive database migration is applied.") return t.featureMigrationRequired;
  if (reason.message === "This guest pass is invalid.") return t.guestPassInvalid;
  if (reason.message === "This guest pass has already been used.") return t.guestPassAlreadyUsed;
  if (reason.message === "This guest pass has expired.") return t.guestPassExpired;
  if (reason.message === "You already have the maximum number of active guest passes.") return t.guestPassLimit;
  return t.errorGeneric;
}

export default function GuestPassPage(props: { token: string; role: Role; language: Language; t: Translations }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const manager = props.role === "staff" || props.role === "admin";
  const [passes, setPasses] = useState<GuestPass[]>([]);
  const [code, setCode] = useState("");
  const [issuedCode, setIssuedCode] = useState("");
  const [loading, setLoading] = useState(!manager);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (manager) return;
    let active = true;
    setLoading(true); setPasses([]); setIssuedCode(""); setError(""); setNotice("");
    api.guestPasses(props.token).then((items) => {
      if (active) setPasses(items);
    }).catch((reason) => {
      if (active) setError(guestPassError(reason, translationsRef.current));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [manager, props.token]);

  async function createPass() {
    setBusy(true);
    setError("");
    setNotice("");
    setIssuedCode("");
    try {
      const created = await api.createGuestPass(props.token);
      setIssuedCode(created.code ?? "");
      setPasses((current) => [created, ...current]);
      setNotice(props.t.guestPassCreated);
    } catch (reason) {
      setError(guestPassError(reason, props.t));
    } finally {
      setBusy(false);
    }
  }

  async function redeem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.redeemGuestPass(props.token, code.trim());
      setCode("");
      setNotice(props.t.guestPassRedeemed);
    } catch (reason) {
      setError(guestPassError(reason, props.t));
    } finally {
      setBusy(false);
    }
  }

  const statusLabel = (status: GuestPass["status"]) => status === "active" ? props.t.guestPassActive : status === "redeemed" ? props.t.guestPassRedeemedStatus : props.t.guestPassExpiredStatus;

  return <section className="guest-pass-page" aria-labelledby="guest-pass-title">
    <div className="page-section-heading">
      <div><div className="section-kicker">{props.t.guestPassTitle}</div>
        <h2 id="guest-pass-title">{props.t.guestPassTitle}<span className="heading-period">.</span></h2>
        <p>{manager ? props.t.guestPassStaffIntro : props.t.guestPassMemberIntro}</p>
      </div>
    </div>
    {error && <div className="message message-error" role="alert">{error}</div>}
    {notice && <div className="message message-success" role="status" aria-live="polite">{notice}</div>}
    {manager ? <form className="profile-page-card guest-pass-redeem-form" onSubmit={(event) => void redeem(event)}>
      <label>{props.t.guestPassCode}<input required minLength={8} maxLength={64} autoComplete="off" value={code} onChange={(event) => setCode(event.target.value)} disabled={busy} /></label>
      <button className="submit-button" type="submit" disabled={busy}>{busy ? props.t.loading : props.t.guestPassRedeem}<ActionIcon name="open" /></button>
    </form> : <>
      <article className="profile-page-card guest-pass-create-card">
        <div><strong>{props.t.guestPassCreateTitle}</strong><p>{props.t.guestPassSecurityNote}</p></div>
        <button className="submit-button" type="button" onClick={() => void createPass()} disabled={busy || loading}>{busy ? props.t.loading : props.t.guestPassCreate}<span aria-hidden="true">+</span></button>
      </article>
      {issuedCode && <div className="guest-pass-code" role="status"><span>{props.t.guestPassShowOnce}</span><code>{issuedCode}</code><button type="button" className="outline-button" onClick={() => void navigator.clipboard?.writeText(issuedCode)}>{props.t.copyCode}</button></div>}
      <section className="guest-pass-history" aria-labelledby="guest-pass-history-title">
        <h3 id="guest-pass-history-title">{props.t.guestPassHistory}</h3>
        {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div>
          : passes.length ? <div className="guest-pass-list">{passes.map((pass) => <article className="guest-pass-row" key={pass.id}>
            <div><strong>{props.t.guestPassLabel} #{pass.id}</strong><span>{props.t.guestPassExpires}: {formatLocalizedDate(new Date(pass.expires_at), props.language, { dateStyle: "medium", timeStyle: "short" })}</span></div>
            <span className={`guest-pass-status is-${pass.status}`}>{statusLabel(pass.status)}</span>
          </article>)}</div>
          : <div className="dashboard-empty">{props.t.guestPassEmpty}</div>}
      </section>
    </>}
  </section>;
}
