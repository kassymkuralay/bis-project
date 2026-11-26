import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Language, MyBookingPayment, PaymentChoice, SavedPaymentMethod } from "./types";
import type { messages } from "./i18n";
import "./payments.css";
import { isVisaPaymentMethod, savedPaymentMethodLabel } from "./paymentMethodLabels";
import { paymentErrorMessage } from "./paymentErrors";

type T = typeof messages.en;
const locale = (language: Language) => language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";

export default function PaymentBox(props: {
  token: string;
  payment: MyBookingPayment;
  language: Language;
  t: T;
  disabled?: boolean;
  onCheckoutStarted: (message: string) => void | Promise<void>;
  onManagePaymentMethods: () => void;
}) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [paying, setPaying] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState("");
  const [methods, setMethods] = useState<SavedPaymentMethod[]>([]);
  const [selectedMethod, setSelectedMethod] = useState<PaymentChoice | "apple_pay">("apple_pay");
  const [loadingMethods, setLoadingMethods] = useState(true);
  const [methodsError, setMethodsError] = useState("");
  const [reloadMethods, setReloadMethods] = useState(0);
  const amount = props.payment.booking_type === "membership" ? 0 : Number(props.payment.price);
  const price = Number.isFinite(amount)
    ? new Intl.NumberFormat(locale(props.language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(amount)
    : props.t.notAvailable;
  const status = props.payment.payment_status;
  const statusText = status === "paid" ? props.t.statusPaid
    : status === "included" ? props.t.membershipIncludedClass
    : status === "pending" ? props.t.statusUnpaid
      : status === "refunded" ? props.t.statusRefunded
        : status === "failed" ? props.t.statusFailed
          : status === "free" ? props.t.statusFree
            : props.t.statusUnpaid;

  useEffect(() => {
    let active = true;
    setLoadingMethods(true);
    setMethodsError("");
    api.paymentMethods(props.token).then((items) => {
      if (!active) return;
      const supported = items.filter(isVisaPaymentMethod);
      setMethods(supported);
      setSelectedMethod((current) => current === "apple_pay" || supported.some((method) => method.id === current) ? current : supported[0]?.id ?? "apple_pay");
    }).catch((reason) => {
      if (active) setMethodsError(paymentErrorMessage(reason, translationsRef.current));
    }).finally(() => { if (active) setLoadingMethods(false); });
    return () => { active = false; };
  }, [props.token, reloadMethods]);

  async function pay() {
    setPaying(true);
    setError("");
    try {
      await api.demoPayBooking(props.token, props.payment.booking_id, selectedMethod);
      await props.onCheckoutStarted(props.t.demoPaymentSuccess);
    } catch (reason) {
      setError(paymentErrorMessage(reason, props.t));
    } finally {
      setPaying(false);
    }
  }

  async function cancelPending() {
    if (!props.payment.payment_id) return;
    setCancelling(true);
    setError("");
    try {
      await api.cancelCheckout(props.token, props.payment.payment_id);
      await props.onCheckoutStarted(props.t.checkoutCancelled);
    } catch (reason) {
      setError(paymentErrorMessage(reason, props.t));
    } finally {
      setCancelling(false);
    }
  }

  return <div className="payment-box">
    <div className="payment-line"><span>{props.t.price}: <strong>{price}</strong></span><span className={`payment-status status-${status}`}>{statusText}</span></div>
    {status === "pending" && <div className="payment-line"><button type="button" className="outline-button" disabled={cancelling || props.disabled || !props.payment.payment_id} onClick={() => void cancelPending()}>{cancelling ? props.t.saving : props.t.cancelCheckout}</button></div>}
    {methodsError && <div className="message message-error" role="alert">{methodsError}<button type="button" className="text-button" onClick={() => setReloadMethods((value) => value + 1)}>{props.t.retry}</button></div>}
    {status !== "paid" && status !== "free" && status !== "included" && status !== "pending" && <>
      {loadingMethods ? <small role="status">{props.t.loading}</small> : <label className="payment-method-select">{props.t.selectSavedPaymentMethod}
        <select value={selectedMethod} onChange={(event) => setSelectedMethod(event.target.value === "apple_pay" ? "apple_pay" : Number(event.target.value))} disabled={paying || props.disabled}>
          <option value="apple_pay">{props.t.applePay}</option>
          {methods.map((method) => <option key={method.id} value={method.id}>{savedPaymentMethodLabel(method.brand, method.last4, props.t)}</option>)}
        </select>
      </label>}
      {methods.length === 0 && <button type="button" className="text-button" onClick={props.onManagePaymentMethods}>{props.t.addVisaCard}</button>}
      <div className="payment-line"><button type="button" className="book-button payment-button" disabled={paying || props.disabled || loadingMethods} onClick={() => void pay()}>{paying ? props.t.saving : props.t.payNow}</button></div>
    </>}
    {error && <div className="payment-error" role="alert">{error}</div>}
  </div>;
}
