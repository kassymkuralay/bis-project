import PaymentBox from "./PaymentBox";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import { demoPaymentMethodLabel } from "./paymentMethodLabels";
import ActionIcon from "./ActionIcon";
import type { Language, MyBookingPayment, PaymentHistoryItem } from "./types";

type Translations = typeof messages.en;

export default function MemberPaymentsPage(props: {
  payments: MyBookingPayment[];
  history: PaymentHistoryItem[];
  historyLoading: boolean;
  historyError: string;
  token: string;
  language: Language;
  t: Translations;
  loading: boolean;
  paymentsError: string;
  onRetry: () => void;
  onRetryHistory: () => void;
  busy: boolean;
  notice: string;
  onCheckoutStarted: (message: string) => void | Promise<void>;
  onManagePaymentMethods: () => void;
}) {
  return (
    <section className="member-payments-page" aria-labelledby="member-payments-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker">{props.t.payments}</div>
          <h2 id="member-payments-title">{props.t.payments}<span className="heading-period">.</span></h2>
          <p>{props.t.paymentsIntro}</p>
        </div>
      </div>
      <div className="message message-info" role="note">{props.t.demoPaymentDisclaimer}</div>
      {props.notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><ActionIcon name="check" />{props.notice}</div>}
      {props.loading ? (
        <div className="dashboard-empty" role="status" aria-live="polite">{props.t.loading}</div>
      ) : props.paymentsError ? (
        <div className="message message-error" role="alert">{props.paymentsError}<button type="button" className="text-button" onClick={props.onRetry}>{props.t.retry}</button></div>
      ) : props.payments.length === 0 ? (
        <div className="dashboard-empty"><span className="empty-symbol" aria-hidden="true">₸</span><strong>{props.t.noPayments}</strong><span>{props.t.noPaymentsHint}</span></div>
      ) : (
        <div className="member-payment-list">
          {props.payments.map((payment) => (
            <article className="member-payment-card" key={payment.booking_id}>
              <div className="member-payment-heading">
                <div><span className="dashboard-booking-kicker">{props.t.myBookings}</span><h3>{payment.class_title}</h3></div>
                <time dateTime={payment.starts_at}>{formatLocalizedDate(new Date(payment.starts_at), props.language, { dateStyle: "medium", timeStyle: "short" })}</time>
              </div>
              <PaymentBox token={props.token} payment={payment} language={props.language} t={props.t} disabled={props.busy} onCheckoutStarted={props.onCheckoutStarted} onManagePaymentMethods={props.onManagePaymentMethods} />
            </article>
          ))}
        </div>
      )}
      <section className="payment-history-section" aria-labelledby="payment-history-title">
        <div className="payment-history-heading">
          <h3 id="payment-history-title">{props.t.paymentHistoryTitle}</h3>
          <p>{props.t.paymentHistoryIntro}</p>
        </div>
        {props.historyError && <div className="message message-error" role="alert">{props.historyError}<button type="button" className="text-button" onClick={props.onRetryHistory}>{props.t.retry}</button></div>}
        {props.historyLoading ? (
          <div className="dashboard-empty" role="status" aria-live="polite">{props.t.loading}</div>
        ) : props.history.length === 0 ? (
          <div className="dashboard-empty"><strong>{props.t.paymentHistoryEmpty}</strong></div>
        ) : (
          <div className="payment-history-list">
            {props.history.map((item) => {
              const method = item.method === "card" ? props.t.paymentCard
                : item.method === "kaspi" ? props.t.paymentKaspi
                  : item.method === "cash" ? props.t.paymentCash
                    : demoPaymentMethodLabel(item.method, props.t);
              const status = item.status === "paid" ? props.t.statusPaid
                : item.status === "pending" ? props.t.statusUnpaid
                  : item.status === "refunded" ? props.t.statusRefunded
                    : item.status === "failed" ? props.t.statusFailed
                      : item.status === "free" ? props.t.statusFree
                        : item.status === "unpaid" ? props.t.statusUnpaid : item.status;
              return (
                <article className="payment-history-row" key={item.id}>
                  <div className="payment-history-class">
                    <strong>{item.membership_name || item.class_title || props.t.notAvailable}</strong>
                    <span>{item.payment_date ? formatLocalizedDate(new Date(item.payment_date), props.language, { dateStyle: "medium", timeStyle: "short" }) : props.t.notAvailable}</span>
                    <small>{props.t.paymentId}: {item.id}</small>
                  </div>
                  <div><small>{props.t.paymentAmount}</small><strong>{item.amount} {item.currency || props.t.notAvailable}</strong></div>
                  <div><small>{props.t.paymentMethod}</small><strong>{method}</strong></div>
                  <div><small>{props.t.paymentStatus}</small><strong className={`payment-history-status status-${item.status}`}>{status}</strong></div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </section>
  );
}
