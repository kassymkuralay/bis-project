import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "./api";
import type { Language, SavedPaymentMethod } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import { savedPaymentMethodLabel } from "./paymentMethodLabels";
import { paymentErrorMessage } from "./paymentErrors";

type T = typeof messages.en;

function formatCardNumber(value: string) {
  return value.replace(/\D/g, "").slice(0, 16).replace(/(\d{4})(?=\d)/g, "$1 ");
}

function validExpiry(value: string) {
  const match = /^(0[1-9]|1[0-2])\/(\d{2})$/.exec(value);
  if (!match) return false;
  const year = 2000 + Number(match[2]);
  const month = Number(match[1]);
  const now = new Date();
  return year > now.getFullYear() || (year === now.getFullYear() && month >= now.getMonth() + 1);
}

export default function PaymentMethodsSection(props: { token: string; language: Language; t: T }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [items, setItems] = useState<SavedPaymentMethod[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [cardNumber, setCardNumber] = useState("");
  const [expiry, setExpiry] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    try { setItems(await api.paymentMethods(props.token)); setError(""); setLoadError(""); }
    catch (reason) { const message = paymentErrorMessage(reason, translationsRef.current); setError(message); setLoadError(message); }
    finally { setLoading(false); }
  }, [props.token]);
  useEffect(() => { void load(); }, [load]);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    const digits = cardNumber.replace(/\D/g, "");
    if (digits !== "4242424242424242" || !validExpiry(expiry)) {
      setError(props.t.invalidTestCard);
      setBusy(false);
      return;
    }
    try {
      const item = await api.addPaymentMethod(props.token, digits, expiry);
      setItems((current) => [item, ...current]);
      setLoadError("");
      setNotice(props.t.cardAdded);
    } catch (reason) { setError(paymentErrorMessage(reason, props.t)); }
    finally {
      // Keep card details only for the duration of the request.
      setCardNumber("");
      setExpiry("");
      setBusy(false);
    }
  }

  async function remove(id: number) {
    setBusy(true); setError(""); setNotice("");
    try {
      await api.removePaymentMethod(props.token, id);
      setItems((current) => current.filter((item) => item.id !== id));
      setNotice(props.t.paymentMethodRemoved);
    } catch (reason) { setError(paymentErrorMessage(reason, props.t)); }
    finally { setBusy(false); }
  }

  return <section className="profile-page-card account-payment-methods" aria-labelledby="saved-methods-title">
    <div className="membership-section-title">
      <div><h2 id="saved-methods-title">{props.t.paymentMethods}</h2><p>{props.t.paymentMethodIntro}</p></div>
    </div>
    {error && <div className="message message-error" role="alert">{error}</div>}
    {!loading && loadError && <button className="text-button" type="button" onClick={() => void load()}>{props.t.retry}</button>}
    {notice && <div className="message message-success" role="status">{notice}</div>}
    <form className="visa-card-form" onSubmit={(event) => void add(event)} aria-label={props.t.addVisaCard}>
      <label>{props.t.cardNumber}<input
        autoComplete="off"
        inputMode="numeric"
        name="test-card-number"
        maxLength={19}
        placeholder="4242 4242 4242 4242"
        required
        value={cardNumber}
        onChange={(event) => setCardNumber(formatCardNumber(event.target.value))}
      /></label>
      <label>{props.t.expiryDate}<input
        autoComplete="off"
        inputMode="numeric"
        maxLength={5}
        name="expiry"
        placeholder={props.t.expiryPlaceholder}
        required
        value={expiry}
        onChange={(event) => {
          const digits = event.target.value.replace(/\D/g, "").slice(0, 4);
          setExpiry(digits.length > 2 ? digits.slice(0, 2) + "/" + digits.slice(2) : digits);
        }}
      /></label>
      <p className="visa-card-hint">{props.t.visaTestCardHint}</p>
      <button className="outline-button" type="submit" disabled={busy || loading}>{busy ? props.t.saving : props.t.addVisaCard}</button>
    </form>
    {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : items.length === 0 ? <div className="dashboard-empty">{props.t.savedPaymentMethodsEmpty}</div> : <div className="saved-method-list">
      {items.map((item) => <article className="saved-method-row" key={item.id}>
        <div><strong>{savedPaymentMethodLabel(item.brand, item.last4, props.t)}</strong><small>{item.created_at ? formatLocalizedDate(new Date(item.created_at), props.language, { dateStyle: "medium" }) : props.t.notAvailable}</small></div>
        <button className="text-button danger-text-button" type="button" disabled={busy} onClick={() => void remove(item.id)}>{props.t.removePaymentMethod}</button>
      </article>)}
    </div>}
  </section>;
}
