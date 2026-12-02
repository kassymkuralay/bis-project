// Admin list of all payments (Week 11, Gulnaz). Shown on the home page for admins only;
// the backend also checks the admin role (GET /api/admin/payments).
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, clearReadCache } from "./api";
import type { Language, PaymentRecord } from "./types";
import { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import "./payments.css";
import { demoPaymentMethodLabel } from "./paymentMethodLabels";

const text = {
  en: {
    kicker: "Payments", title: "Payments", refresh: "Refresh", loading: "Loading…",
    empty: "No payments yet.", error: "Payments could not be loaded.",
    member: "Member", className: "Class", amount: "Amount", method: "Method",
    status: "Status", date: "Date", revenue: "Paid total", count: "Payments",
  },
  ru: {
    kicker: "Оплаты", title: "Оплаты", refresh: "Обновить", loading: "Загрузка…",
    empty: "Оплат пока нет.", error: "Не удалось загрузить оплаты.",
    member: "Участник", className: "Занятие", amount: "Сумма", method: "Способ",
    status: "Статус", date: "Дата", revenue: "Сумма оплат", count: "Оплат",
  },
  kk: {
    kicker: "Төлемдер", title: "Төлемдер", refresh: "Жаңарту", loading: "Жүктелуде…",
    empty: "Әзірге төлем жоқ.", error: "Төлемдерді жүктеу мүмкін болмады.",
    member: "Мүше", className: "Сабақ", amount: "Сомасы", method: "Тәсілі",
    status: "Статус", date: "Күні", revenue: "Төлем сомасы", count: "Төлемдер",
  },
} as const;

function locale(language: Language): string {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

export default function AdminPayments(props: { token: string; language: Language }) {
  const { token, language } = props;
  const t = text[language];
  const appText = messages[language];
  const [items, setItems] = useState<PaymentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setItems(await api.adminPayments(token));
    } catch {
      setError("failed");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const paidTotal = useMemo(
    () => items.filter((p) => p.status === "paid").reduce((sum, p) => sum + Number(p.amount), 0),
    [items],
  );
  const money = (value: number) =>
    new Intl.NumberFormat(locale(language), { maximumFractionDigits: 0 }).format(value) + " ₸";

  return (
    <section className="management-section admin-payments">
      <div className="management-heading">
        <div>
          <div className="section-kicker"><span>₸</span> / {t.kicker}</div>
          <h2>{t.title}<span className="heading-period">.</span></h2>
        </div>
        <button className="outline-button" type="button" onClick={() => { clearReadCache(); void load(); }} disabled={loading}>
          {t.refresh}
        </button>
      </div>

      <p className="payment-simulation-note" role="note">{appText.simulatedPaymentNotice}</p>

      <div className="admin-payments-stats">
        <div><span>{t.count}</span><strong>{items.length}</strong></div>
        <div><span>{t.revenue}</span><strong>{money(paidTotal)}</strong></div>
      </div>

      {error ? (
        <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{t.error}</div>
      ) : loading ? (
        <div className="people-empty">{t.loading}</div>
      ) : items.length === 0 ? (
        <div className="people-empty">{t.empty}</div>
      ) : (
        <div className="admin-payments-table-wrap">
          <table className="admin-payments-table">
            <thead>
              <tr>
                <th>#</th><th>{t.member}</th><th>{t.className}</th><th>{t.amount}</th>
                <th>{t.method}</th><th>{t.status}</th><th>{t.date}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.id}>
                  <td>{p.id}</td>
                  <td>{p.member_name}<small>{p.member_email}</small></td>
                  <td>{p.class_title ?? "—"}</td>
                  <td>{money(Number(p.amount))}</td>
                  <td>{p.method === "card" ? appText.paymentCard : p.method === "kaspi" ? appText.paymentKaspi : p.method === "cash" ? appText.paymentCash : demoPaymentMethodLabel(p.method, appText)}</td>
                  <td><span className={"payment-status status-" + p.status}>{p.status === "paid" ? appText.statusPaid : p.status === "pending" ? appText.statusPending : p.status === "refunded" ? appText.statusRefunded : p.status === "failed" ? appText.statusFailed : p.status === "unpaid" ? appText.statusUnpaid : p.status}</span></td>
                  <td>{p.paid_at || p.created_at
                    ? formatLocalizedDate(new Date(p.paid_at ?? p.created_at ?? ""), language, { dateStyle: "medium", timeStyle: "short" })
                    : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
