import { formatLocalizedDate } from "./dateFormat";
import { demoPaymentMethodLabel } from "./paymentMethodLabels";
import { promoCopy } from "./promoCopy";
import type { Language } from "./types";
import type { messages } from "./i18n";
import "./payments.css";

type Translations = typeof messages.en;

export interface ReceiptPayment {
  id: number;
  class_title?: string | null;
  membership_name?: string | null;
  amount: string | number;
  currency: string | null;
  method: string | null;
  status: string;
  payment_date?: string | null;
  created_at?: string | null;
  paid_at?: string | null;
}

function money(value: string | number, currency: string | null, language: Language, unavailable: string) {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return unavailable;
  try {
    return new Intl.NumberFormat(language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ", {
      style: "currency",
      currency: currency || "KZT",
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${amount.toFixed(2)} ${currency || "KZT"}`;
  }
}

export default function PaymentReceipt(props: {
  payment: ReceiptPayment;
  language: Language;
  t: Translations;
  originalAmount?: string | number;
  discountAmount?: string | number;
}) {
  const { payment, language, t } = props;
  const promo = promoCopy[language];
  const paymentDate = payment.paid_at || payment.payment_date || payment.created_at;
  const date = paymentDate ? new Date(paymentDate) : null;
  const status = payment.status === "paid" ? t.statusPaid
    : payment.status === "refunded" ? t.statusRefunded
      : payment.status === "pending" ? t.statusPending
        : payment.status === "failed" ? t.statusFailed
          : payment.status === "free" ? t.statusFree
            : payment.status;
  const method = payment.method === "apple_pay" ? t.applePay
    : demoPaymentMethodLabel(payment.method, t);
  const discount = Number(props.discountAmount ?? 0);
  const original = props.originalAmount ?? payment.amount;

  return <section className="payment-receipt" aria-labelledby={`payment-receipt-${payment.id}`} role="status" aria-live="polite">
    <h3 id={`payment-receipt-${payment.id}`}>{t.paymentReceiptTitle}</h3>
    <dl>
      <div><dt>{t.receiptItem}</dt><dd>{payment.class_title || payment.membership_name || t.notAvailable}</dd></div>
      <div><dt>{promo.original}</dt><dd>{money(original, payment.currency, language, t.notAvailable)}</dd></div>
      {discount > 0 && <div><dt>{promo.discount}</dt><dd>−{money(props.discountAmount ?? 0, payment.currency, language, t.notAvailable)}</dd></div>}
      <div className="payment-receipt-total"><dt>{t.finalPaidAmount}</dt><dd>{money(payment.amount, payment.currency, language, t.notAvailable)}</dd></div>
      <div><dt>{t.paymentId}</dt><dd>{payment.id}</dd></div>
      <div><dt>{t.paymentDate}</dt><dd>{date && !Number.isNaN(date.getTime()) ? formatLocalizedDate(date, language, { dateStyle: "medium", timeStyle: "short" }) : t.notAvailable}</dd></div>
      <div><dt>{t.paymentMethod}</dt><dd>{method || t.notAvailable}</dd></div>
      <div><dt>{t.paymentStatus}</dt><dd>{status}</dd></div>
    </dl>
  </section>;
}
