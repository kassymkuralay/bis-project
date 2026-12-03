import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { PromoQuote } from "./api";
import { promoCopy } from "./promoCopy";
import "./promotions.css";
import type { GymClass, Language, PaymentChoice, SavedPaymentMethod, User } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import ActionIcon from "./ActionIcon";
import { isVisaPaymentMethod, savedPaymentMethodLabel } from "./paymentMethodLabels";
import { paymentErrorMessage } from "./paymentErrors";
import PaymentReceipt from "./PaymentReceipt";
import type { ReceiptPayment } from "./PaymentReceipt";
import type { PaymentRecord } from "./types";
import { receiptAmountsFromPersistedPayment } from "./receiptPricing";

type Translations = typeof messages.en;

function locale(language: Language) {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

function money(value: string | number | null | undefined, language: Language, unavailable: string) {
  if (value == null || !Number.isFinite(Number(value))) return unavailable;
  return new Intl.NumberFormat(locale(language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(Number(value));
}

function dateTime(value: string | null | undefined, language: Language, unavailable: string) {
  if (!value) return unavailable;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? unavailable : formatLocalizedDate(date, language, { dateStyle: "full", timeStyle: "short" });
}

export default function CheckoutPage(props: {
  gymClass: GymClass | null;
  user: User | null;
  token: string;
  language: Language;
  t: Translations;
  loading: boolean;
  busy: boolean;
  error: string;
  notice: string;
  onBack: () => void;
  onPay: (choice: PaymentChoice, promo?: PromoQuote) => Promise<PaymentRecord | null>;
  onSignIn: () => void;
  onManagePaymentMethods: () => void;
}) {
  const item = props.gymClass;
  const copy = promoCopy[props.language];
  const [code, setCode] = useState("");
  const [quote, setQuote] = useState<PromoQuote | undefined>();
  const [promoBusy, setPromoBusy] = useState(false);
  const [promoError, setPromoError] = useState("");
  const promoVersion = useRef(0);
  const promoUnapplied = code.trim().length > 0 && !quote;

  useEffect(() => {
    promoVersion.current += 1;
    setCode(""); setQuote(undefined); setPromoError(""); setPromoBusy(false);
    return () => { promoVersion.current += 1; };
  }, [item?.id, item?.price, props.token]);

  async function applyPromo() {
    if (!item || promoBusy || props.busy) return;
    if (!code.trim()) { setPromoError("empty"); return; }
    const version = ++promoVersion.current;
    setPromoBusy(true); setPromoError(""); setQuote(undefined);
    try {
      const result = await api.promoQuote(props.token, item.id, code.trim());
      if (version !== promoVersion.current) return;
      if (!Number.isFinite(Number(result.total)) || Number(result.total) <= 0 || Number(result.discount) <= 0 || Number(result.original) !== Number(item.price)) {
        setPromoError("retry"); return;
      }
      setQuote(result); setCode(result.code);
    } catch (reason) {
      if (version === promoVersion.current) setPromoError(reason instanceof ApiError && reason.status === 400 ? "invalid" : "unavailable");
    } finally {
      if (version === promoVersion.current) setPromoBusy(false);
    }
  }

  function clearPromo() {
    promoVersion.current += 1;
    setCode(""); setQuote(undefined); setPromoError(""); setPromoBusy(false);
  }
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const amount = item?.price == null ? null : Number(item.price);
  const priceKnown = amount !== null && Number.isFinite(amount) && amount > 0;
  const [methods, setMethods] = useState<SavedPaymentMethod[]>([]);
  const [methodsLoading, setMethodsLoading] = useState(false);
  const [methodsError, setMethodsError] = useState("");
  const [selectedMethod, setSelectedMethod] = useState<PaymentChoice | "">("apple_pay");
  const [paid, setPaid] = useState(false);
  const [receipt, setReceipt] = useState<{ payment: ReceiptPayment; originalAmount: string | number; discountAmount?: string | number } | null>(null);
  const [reloadMethods, setReloadMethods] = useState(0);

  useEffect(() => {
    if (!props.token || props.user?.role !== "member") return;
    let active = true;
    setMethodsLoading(true);
    api.paymentMethods(props.token)
      .then((items) => {
        if (!active) return;
        const supported = items.filter(isVisaPaymentMethod);
        setMethods(supported);
        setSelectedMethod((current) => current === "apple_pay" || supported.some((method) => method.id === current) ? current : supported[0]?.id ?? "apple_pay");
        setMethodsError("");
      })
      .catch((reason) => {
        if (active) setMethodsError(paymentErrorMessage(reason, translationsRef.current));
      })
      .finally(() => { if (active) setMethodsLoading(false); });
    return () => { active = false; };
  }, [props.token, props.user?.role, reloadMethods]);

  useEffect(() => { setPaid(false); setReceipt(null); }, [item?.id]);

  async function pay() {
    if (selectedMethod === "" || promoBusy || promoUnapplied || paid || props.busy) return;
    const appliedQuote = quote;
    const payment = await props.onPay(selectedMethod, appliedQuote);
    if (payment) {
      setReceipt({
        payment: { ...payment, payment_date: payment.paid_at || payment.created_at },
        ...receiptAmountsFromPersistedPayment(payment.amount, appliedQuote),
      });
      setPaid(true);
    } else if (appliedQuote) { setQuote(undefined); setPromoError("retry"); }
  }

  return (
    <section className="checkout-page" aria-labelledby="checkout-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker"><span>02</span> / {props.t.checkoutStep}</div>
          <h2 id="checkout-title">{props.t.checkoutTitle}<span className="heading-period">.</span></h2>
          <p>{props.t.checkoutIntro}</p>
        </div>
        <button className="text-button checkout-back" type="button" onClick={props.onBack}><ActionIcon name="back" />{props.t.backToClass}</button>
      </div>

      {!props.user && <div className="message message-error" role="alert">{props.t.loginRequired}<button className="outline-button" type="button" onClick={props.onSignIn}>{props.t.login}</button></div>}
      {props.error && <div className="message message-error" role="alert" aria-atomic="true">{props.error}</div>}
      {props.notice && <div className="message message-success" role="status" aria-live="polite">{props.notice}</div>}
      {receipt && <PaymentReceipt payment={receipt.payment} originalAmount={receipt.originalAmount} discountAmount={receipt.discountAmount} language={props.language} t={props.t} />}
      {props.loading ? <div className="dashboard-empty" role="status" aria-live="polite">{props.t.loading}</div> : !item ? (
        <div className="dashboard-empty"><strong>{props.t.checkoutClassMissing}</strong><button className="outline-button" type="button" onClick={props.onBack}>{props.t.browseClasses}</button></div>
      ) : (
        <div className="checkout-layout">
          <article className="profile-page-card checkout-order-card">
            <div className="checkout-card-heading"><div><span className="section-kicker">{props.t.orderSummary}</span><h3>{item.title}</h3></div><span className="checkout-price">{money(item.price, props.language, props.t.notAvailable)}</span></div>
            <dl className="checkout-facts">
              <div><dt>{props.t.trainer}</dt><dd>{item.trainer?.trim() || props.t.notAvailable}</dd></div>
              <div><dt>{props.t.dateAndTime}</dt><dd>{dateTime(item.starts_at, props.language, props.t.notAvailable)}</dd></div>
              <div><dt>{props.t.branch}</dt><dd>{item.branch_name?.trim() || props.t.notAvailable}</dd></div>
              <div><dt>{props.t.location}</dt><dd>{item.exact_location?.trim() || item.location?.trim() || props.t.notAvailable}</dd></div>
              <div><dt>{props.t.duration}</dt><dd>{item.duration_minutes > 0 ? `${item.duration_minutes} ${props.t.minutes}` : props.t.notAvailable}</dd></div>
              <div><dt>{props.t.availableSeats}</dt><dd>{item.remaining_capacity} / {item.capacity}</dd></div>
            </dl>
          </article>

          <aside className="profile-page-card checkout-payment-card" aria-labelledby="checkout-payment-title">
            <span className="section-kicker">{props.t.paymentMethod}</span>
            <h3 id="checkout-payment-title">{props.t.paymentMethods}</h3>
            <p className="payment-simulation-note" role="note">{props.t.simulatedPaymentNotice}</p>
            {methodsLoading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : (
              <div className="checkout-method-list" role="radiogroup" aria-label={props.t.selectSavedPaymentMethod}>
                <label className="checkout-method-option">
                  <input type="radio" name="checkout-method" value="apple_pay" checked={selectedMethod === "apple_pay"} onChange={() => setSelectedMethod("apple_pay")} />
                  <span><strong>{props.t.applePay}</strong><small>{props.t.applePayOneClick}</small></span>
                </label>
                {methods.map((method) => <label className="checkout-method-option" key={method.id}>
                  <input type="radio" name="checkout-method" value={method.id} checked={selectedMethod === method.id} onChange={() => setSelectedMethod(method.id)} />
                  <span><strong>{savedPaymentMethodLabel(method.brand, method.last4, props.t)}</strong></span>
                </label>)}
              </div>
            )}
            {!methodsLoading && methods.length === 0 && <button className="text-button" type="button" onClick={props.onManagePaymentMethods}>{props.t.addVisaCard}</button>}
            {methodsError && <div className="message message-error" role="alert">{methodsError}<button type="button" className="text-button" onClick={() => setReloadMethods((value) => value + 1)}>{props.t.retry}</button></div>}
            {props.user?.role === "member" && priceKnown && !paid && <form className="promo-form" onSubmit={(event) => { event.preventDefault(); void applyPromo(); }}>
              <label htmlFor="checkout-promo">{copy.label}</label>
              <div className="promo-controls">
                <input id="checkout-promo" maxLength={32} autoComplete="off" spellCheck={false} value={code}
                  disabled={props.busy || promoBusy} aria-invalid={!!promoError} aria-describedby={promoError ? "promo-error" : undefined}
                  onChange={(event) => { promoVersion.current += 1; setCode(event.target.value); setQuote(undefined); setPromoError(""); }} />
                <button className="outline-button" type="submit" disabled={props.busy || promoBusy || !!quote}>{promoBusy ? props.t.loading : copy.apply}</button>
                {code && <button className="text-button" type="button" onClick={clearPromo} disabled={props.busy}>{copy.remove}</button>}
              </div>
              {promoError && <p id="promo-error" role="alert">{copy[promoError]}</p>}
              {quote && <p className="promo-success" role="status">{copy.applied}: {quote.code}</p>}
            </form>}
            {quote && <dl className="promo-summary"><div><dt>{copy.original}</dt><dd>{money(quote.original, props.language, props.t.notAvailable)}</dd></div><div><dt>{copy.discount}</dt><dd>−{money(quote.discount, props.language, props.t.notAvailable)}</dd></div></dl>}
            <div className="checkout-total"><span>{props.t.checkoutTotal}</span><strong>{money(quote?.total ?? item.price, props.language, props.t.notAvailable)}</strong></div>
            {amount === 0 && <p className="checkout-inline-note">{props.t.freeClassUseBooking}</p>}
            <button className="submit-button checkout-pay-button" type="button" onClick={() => void pay()} disabled={!props.user || !priceKnown || item.remaining_capacity <= 0 || props.busy || paid || promoBusy || promoUnapplied || selectedMethod === ""}>
              {props.busy ? props.t.saving : paid ? props.t.statusPaid : props.t.payNow}
            </button>
          </aside>
        </div>
      )}
    </section>
  );
}
