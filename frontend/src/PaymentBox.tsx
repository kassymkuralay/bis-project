// Payment block on one booking in "My Bookings" (Week 11, Gulnaz).
// Demo payment: no card number is entered, sent or stored.
import { useState } from "react";
import { api, ApiError } from "./api";
import type { Language, MyBookingPayment, PaymentMethod } from "./types";
import "./payments.css";

const text = {
  en: {
    price: "Price",
    unpaid: "Not paid",
    paid: "Paid",
    refunded: "Refunded",
    failed: "Payment failed",
    pending: "Pending",
    free: "Free class",
    pay: "Pay",
    paying: "Paying…",
    method: "Payment method",
    card: "Card (demo)",
    kaspi: "Kaspi (demo)",
    cash: "Cash at the gym",
    success: "Payment completed for",
    alreadyPaid: "This booking is already paid.",
    notActive: "Only an active booking can be paid.",
    notFound: "This booking could not be found.",
    generic: "Payment failed. Please try again.",
    demoNote: "Demo payment — no card details are needed.",
  },
  ru: {
    price: "Цена",
    unpaid: "Не оплачено",
    paid: "Оплачено",
    refunded: "Возвращено",
    failed: "Ошибка оплаты",
    pending: "В обработке",
    free: "Бесплатное занятие",
    pay: "Оплатить",
    paying: "Оплата…",
    method: "Способ оплаты",
    card: "Карта (демо)",
    kaspi: "Kaspi (демо)",
    cash: "Наличными в зале",
    success: "Оплата прошла для",
    alreadyPaid: "Это бронирование уже оплачено.",
    notActive: "Оплатить можно только активное бронирование.",
    notFound: "Бронирование не найдено.",
    generic: "Оплата не прошла. Попробуйте ещё раз.",
    demoNote: "Демо-оплата — данные карты не нужны.",
  },
  kk: {
    price: "Бағасы",
    unpaid: "Төленбеген",
    paid: "Төленді",
    refunded: "Қайтарылды",
    failed: "Төлем сәтсіз",
    pending: "Өңделуде",
    free: "Тегін сабақ",
    pay: "Төлеу",
    paying: "Төленуде…",
    method: "Төлеу тәсілі",
    card: "Карта (демо)",
    kaspi: "Kaspi (демо)",
    cash: "Залда қолма-қол",
    success: "Төлем сәтті өтті:",
    alreadyPaid: "Бұл брондау бұрын төленген.",
    notActive: "Тек белсенді брондауды төлеуге болады.",
    notFound: "Брондау табылмады.",
    generic: "Төлем өтпеді. Қайта көріңіз.",
    demoNote: "Демо төлем — карта деректері қажет емес.",
  },
} as const;

function formatPrice(value: string, language: Language): string {
  const locale = language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(Number(value)) + " ₸";
}

export default function PaymentBox(props: {
  token: string;
  payment: MyBookingPayment;
  language: Language;
  disabled?: boolean;
  onPaid: (message: string) => void;
}) {
  const { payment, language } = props;
  const t = text[language];
  const [method, setMethod] = useState<PaymentMethod>("card");
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState("");

  if (payment.payment_status === "free") {
    return <div className="payment-box"><span className="payment-status status-free">{t.free}</span></div>;
  }

  const isPaid = payment.payment_status === "paid";
  const statusLabel =
    payment.payment_status === "paid" ? t.paid
      : payment.payment_status === "refunded" ? t.refunded
        : payment.payment_status === "failed" ? t.failed
          : payment.payment_status === "pending" ? t.pending
            : t.unpaid;

  async function pay() {
    setPaying(true);
    setError("");
    try {
      await api.pay(props.token, payment.booking_id, method);
      props.onPaid(t.success + " " + payment.class_title + ".");
    } catch (reason) {
      const detail = reason instanceof ApiError ? reason.message : "";
      setError(
        detail === "This booking is already paid." ? t.alreadyPaid
          : detail === "Only an active booking can be paid." ? t.notActive
            : detail === "This booking could not be found." ? t.notFound
              : t.generic,
      );
    } finally {
      setPaying(false);
    }
  }

  return (
    <div className="payment-box">
      <div className="payment-line">
        <span>{t.price}: <strong>{formatPrice(payment.price, language)}</strong></span>
        <span className={"payment-status status-" + payment.payment_status}>{statusLabel}</span>
      </div>
      {!isPaid && (
        <div className="payment-line">
          <select
            aria-label={t.method}
            value={method}
            onChange={(event) => setMethod(event.target.value as PaymentMethod)}
            disabled={paying || props.disabled}
          >
            <option value="card">{t.card}</option>
            <option value="kaspi">{t.kaspi}</option>
            <option value="cash">{t.cash}</option>
          </select>
          <button
            type="button"
            className="book-button payment-button"
            onClick={() => void pay()}
            disabled={paying || props.disabled}
          >
            {paying ? t.paying : t.pay}<span aria-hidden="true">↗</span>
          </button>
        </div>
      )}
      {!isPaid && <small className="payment-note">{t.demoNote}</small>}
      {error && <div className="payment-error" role="alert">{error}</div>}
    </div>
  );
}
