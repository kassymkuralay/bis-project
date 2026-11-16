import PaymentBox from "./PaymentBox";
import type { messages } from "./i18n";
import type { Language, MyBookingPayment } from "./types";

type Translations = typeof messages.en;

export default function MemberPaymentsPage(props: {
  payments: MyBookingPayment[];
  token: string;
  language: Language;
  t: Translations;
  loading: boolean;
  busy: boolean;
  notice: string;
  onPaid: (message: string) => void;
}) {
  return (
    <section className="member-payments-page" aria-labelledby="member-payments-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker"><span>01</span> / {props.t.payments}</div>
          <h2 id="member-payments-title">{props.t.payments}<span className="heading-period">.</span></h2>
          <p>{props.t.paymentsIntro}</p>
        </div>
      </div>
      {props.notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{props.notice}</div>}
      {props.loading ? (
        <div className="dashboard-empty" role="status" aria-live="polite">{props.t.loading}</div>
      ) : props.payments.length === 0 ? (
        <div className="dashboard-empty"><span className="empty-symbol" aria-hidden="true">₸</span><strong>{props.t.noPayments}</strong><span>{props.t.noPaymentsHint}</span></div>
      ) : (
        <div className="member-payment-list">
          {props.payments.map((payment) => (
            <article className="member-payment-card" key={payment.booking_id}>
              <div className="member-payment-heading">
                <div><span className="dashboard-booking-kicker">{props.t.myBookings}</span><h3>{payment.class_title}</h3></div>
                <time dateTime={payment.starts_at}>{new Intl.DateTimeFormat(props.language === "en" ? "en-US" : props.language === "ru" ? "ru-RU" : "kk-KZ", { dateStyle: "medium", timeStyle: "short" }).format(new Date(payment.starts_at))}</time>
              </div>
              <PaymentBox token={props.token} payment={payment} language={props.language} disabled={props.busy} onPaid={props.onPaid} />
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
