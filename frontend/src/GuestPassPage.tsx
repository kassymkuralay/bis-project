import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";
import type { AdminGuestPassRecord, GuestPass, Language, Role } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";

type Translations = typeof messages.en;

function guestPassError(reason: unknown, t: Translations): string {
  if (!(reason instanceof ApiError)) return t.networkError;
  const message = reason.message.toLowerCase();
  if (message.includes("migration")) return t.featureMigrationRequired;
  if (message.includes("active membership")) return t.guestPassActiveMembershipRequired;
  if (message.includes("invalid")) return t.guestPassInvalid;
  if (message.includes("already been used")) return t.guestPassAlreadyUsed;
  if (message.includes("expired")) return t.guestPassExpired;
  if (message.includes("maximum number")) return t.guestPassLimit;
  return t.errorGeneric;
}

function dateLabel(value: string | null, language: Language, t: Translations): string {
  if (!value) return t.notAvailable;
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? t.notAvailable
    : formatLocalizedDate(date, language, { dateStyle: "medium", timeStyle: "short" });
}

export default function GuestPassPage(props: { token: string; role: Role; language: Language; t: Translations }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const isMember = props.role === "member";
  const isAdmin = props.role === "admin";
  const [passes, setPasses] = useState<GuestPass[]>([]);
  const [adminPasses, setAdminPasses] = useState<AdminGuestPassRecord[]>([]);
  const [issuedCode, setIssuedCode] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    const request = isAdmin ? api.adminGuestPasses(props.token) : isMember ? api.guestPasses(props.token) : Promise.resolve([]);
    request.then((items) => {
      if (!active) return;
      if (isAdmin) setAdminPasses(items as AdminGuestPassRecord[]);
      else setPasses(items as GuestPass[]);
    }).catch((reason) => {
      if (active) setError(guestPassError(reason, translationsRef.current));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [isAdmin, isMember, props.token, retry]);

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

  const statusLabel = (status: GuestPass["status"]) => status === "active" ? props.t.guestPassActive : status === "redeemed" ? props.t.guestPassRedeemedStatus : props.t.guestPassExpiredStatus;
  const title = props.t.guestPassTitle;

  return <section className="guest-pass-page" aria-labelledby="guest-pass-title">
    <div className="page-section-heading">
      <div><div className="section-kicker">{title}</div>
        <h2 id="guest-pass-title">{title}<span className="heading-period">.</span></h2>
        <p>{isAdmin ? props.t.guestPassAdminIntro : props.t.guestPassMemberIntro}</p>
      </div>
    </div>
    {error && <div className="message message-error" role="alert">{error}<button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>{props.t.retry}</button></div>}
    {notice && <div className="message message-success" role="status" aria-live="polite">{notice}</div>}

    {isMember && <>
      <article className="profile-page-card guest-pass-create-card">
        <div><strong>{props.t.guestPassCreateTitle}</strong><p>{props.t.guestPassSecurityNote}</p></div>
        <button className="submit-button" type="button" onClick={() => void createPass()} disabled={busy || loading}>{busy ? props.t.loading : props.t.guestPassCreate}<span aria-hidden="true">+</span></button>
      </article>
      {issuedCode && <div className="guest-pass-code" role="status"><span>{props.t.guestPassShowOnce}</span><code>{issuedCode}</code><button type="button" className="outline-button" onClick={() => void navigator.clipboard?.writeText(issuedCode)}>{props.t.copyCode}</button></div>}
      <section className="guest-pass-history" aria-labelledby="guest-pass-history-title">
        <h3 id="guest-pass-history-title">{props.t.guestPassHistory}</h3>
        {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div>
          : passes.length ? <div className="guest-pass-list">{passes.map((pass) => <article className="guest-pass-row" key={pass.id}>
            <div><strong>{props.t.guestPassLabel} #{pass.id}</strong><span>{props.t.guestPassExpires}: {dateLabel(pass.expires_at, props.language, props.t)}</span></div>
            <span className={`guest-pass-status is-${pass.status}`}>{statusLabel(pass.status)}</span>
          </article>)}</div>
          : <div className="dashboard-empty">{props.t.guestPassEmpty}</div>}
      </section>
    </>}

    {isAdmin && <section className="guest-pass-history" aria-labelledby="guest-pass-admin-history-title">
      <h3 id="guest-pass-admin-history-title">{props.t.guestPassHistory}</h3>
      {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div>
        : adminPasses.length ? <div className="guest-pass-list">{adminPasses.map((pass) => <article className="guest-pass-row guest-pass-admin-row" key={pass.id}>
          <div>
            <strong>{props.t.guestPassLabel} #{pass.id} · {props.t.guestPassIssuer}: {pass.issuer_name}</strong>
            <span>{props.t.guestPassRecipient}: {pass.recipient_name || props.t.guestPassNotRedeemed}</span>
            <span>{props.t.guestPassBooking}: {pass.class_name ? `${pass.class_name} · ${dateLabel(pass.class_starts_at, props.language, props.t)}` : props.t.notAvailable}</span>
            <span>{props.t.guestPassExpires}: {dateLabel(pass.expires_at, props.language, props.t)}</span>
          </div>
          <span className={`guest-pass-status is-${pass.status}`}>{statusLabel(pass.status)}</span>
        </article>)}</div>
          : <div className="dashboard-empty">{props.t.guestPassAdminEmpty}</div>}
    </section>}

    {!isMember && !isAdmin && <div className="dashboard-empty">{props.t.errorNoPermission}</div>}
  </section>;
}
