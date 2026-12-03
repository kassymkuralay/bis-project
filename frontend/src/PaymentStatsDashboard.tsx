// Admin payment statistics dashboard (Week 13, Kassym Gulnaz).
// Shown at the top of /admin/payments. Data: GET /api/admin/payment-stats (admin only).
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, clearReadCache } from "./api";
import { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import { demoPaymentMethodLabel } from "./paymentMethodLabels";
import type { Language, PaymentStats } from "./types";
import "./admin-overview.css";
import "./payment-stats.css";

const text = {
  en: {
    kicker: "Statistics", title: "Payment dashboard", refresh: "Refresh", loading: "Loading…",
    error: "Payment statistics could not be loaded.", empty: "No paid payments in this period.",
    revenue: "Total revenue", paid: "paid payments", period: "Last {days} days",
    vsPrevious: "vs previous {days} days", average: "Average payment", refunded: "Refunded",
    refunds: "refunds", activeMemberships: "Active memberships", pending: "pending",
    noMemberships: "Memberships are not set up yet", dailyRevenue: "Revenue by day",
    byMethod: "By payment method", bySource: "By source", topItems: "Top classes and plans",
    byPlan: "Active memberships by plan", payments: "payments", range: "Period",
    source_class: "Single classes", source_membership: "Memberships", source_other: "Other",
    other: "Other", noData: "No data yet.", tableView: "Show as table", date: "Date",
    amount: "Revenue", count: "Payments",
  },
  ru: {
    kicker: "Статистика", title: "Дашборд оплат", refresh: "Обновить", loading: "Загрузка…",
    error: "Не удалось загрузить статистику оплат.", empty: "За этот период оплат нет.",
    revenue: "Общий доход", paid: "оплат", period: "Последние {days} дн.",
    vsPrevious: "к предыдущим {days} дн.", average: "Средний платёж", refunded: "Возвраты",
    refunds: "возвратов", activeMemberships: "Активные абонементы", pending: "ожидают",
    noMemberships: "Абонементы ещё не настроены", dailyRevenue: "Доход по дням",
    byMethod: "По способу оплаты", bySource: "По источнику", topItems: "Топ занятий и тарифов",
    byPlan: "Активные абонементы по тарифам", payments: "оплат", range: "Период",
    source_class: "Разовые занятия", source_membership: "Абонементы", source_other: "Другое",
    other: "Другое", noData: "Пока нет данных.", tableView: "Показать таблицей", date: "Дата",
    amount: "Доход", count: "Оплат",
  },
  kk: {
    kicker: "Статистика", title: "Төлемдер дашборды", refresh: "Жаңарту", loading: "Жүктелуде…",
    error: "Төлем статистикасын жүктеу мүмкін болмады.", empty: "Бұл кезеңде төлем жоқ.",
    revenue: "Жалпы табыс", paid: "төлем", period: "Соңғы {days} күн",
    vsPrevious: "алдыңғы {days} күнмен салыстырғанда", average: "Орташа төлем", refunded: "Қайтарылғаны",
    refunds: "қайтарым", activeMemberships: "Белсенді абонементтер", pending: "күтуде",
    noMemberships: "Абонементтер әлі бапталмаған", dailyRevenue: "Күндер бойынша табыс",
    byMethod: "Төлеу тәсілі бойынша", bySource: "Көзі бойынша", topItems: "Үздік сабақтар мен тарифтер",
    byPlan: "Тарифтер бойынша белсенді абонементтер", payments: "төлем", range: "Кезең",
    source_class: "Бір реттік сабақтар", source_membership: "Абонементтер", source_other: "Басқа",
    other: "Басқа", noData: "Әзірге дерек жоқ.", tableView: "Кесте түрінде көрсету", date: "Күні",
    amount: "Табыс", count: "Төлемдер",
  },
} as const;

const RANGES = [7, 30, 90] as const;

function locale(language: Language): string {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

export default function PaymentStatsDashboard(props: { token: string; language: Language }) {
  const { token, language } = props;
  const t = text[language];
  const appText = messages[language];
  const [days, setDays] = useState<(typeof RANGES)[number]>(30);
  const [stats, setStats] = useState<PaymentStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [showTable, setShowTable] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(false);
    try {
      // getTimezoneOffset() is minutes BEHIND UTC, so Almaty (UTC+5) gives -300.
      setStats(await api.adminPaymentStats(token, days, -new Date().getTimezoneOffset()));
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, [token, days]);

  useEffect(() => {
    void load();
  }, [load]);

  const money = useCallback(
    (value: string | number) =>
      new Intl.NumberFormat(locale(language), { maximumFractionDigits: 0 }).format(Number(value)) + " ₸",
    [language],
  );
  const fill = (template: string) => template.replace("{days}", String(days));

  const methodLabel = (method: string) => {
    const normalized = method.toLowerCase();
    if (normalized === "card") return appText.paymentCard;
    if (normalized === "kaspi") return appText.paymentKaspi;
    if (normalized === "cash") return appText.paymentCash;
    if (normalized === "other") return t.other;
    return demoPaymentMethodLabel(method, appText);
  };
  const sourceLabel = (source: string) =>
    source === "class" ? t.source_class : source === "membership" ? t.source_membership : t.source_other;

  const change = useMemo(() => {
    if (!stats) return null;
    const current = Number(stats.totals.period_revenue);
    const previous = Number(stats.totals.previous_period_revenue);
    if (previous <= 0) return null;
    return Math.round(((current - previous) / previous) * 100);
  }, [stats]);

  return (
    <section className="management-section payment-stats" aria-labelledby="payment-stats-title">
      <div className="management-heading payment-stats-heading">
        <div>
          <div className="section-kicker"><span>₸</span> / {t.kicker}</div>
          <h2 id="payment-stats-title">{t.title}<span className="heading-period">.</span></h2>
        </div>
        <div className="payment-stats-controls">
          <div className="admin-filter" role="group" aria-label={t.range}>
            {RANGES.map((value) => (
              <button
                key={value}
                type="button"
                className={value === days ? "selected" : ""}
                aria-pressed={value === days}
                onClick={() => setDays(value)}
              >
                {value}d
              </button>
            ))}
          </div>
          <button className="outline-button" type="button" onClick={() => { clearReadCache(); void load(); }} disabled={loading}>
            {t.refresh}
          </button>
        </div>
      </div>

      {error ? (
        <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{t.error}</div>
      ) : loading && !stats ? (
        <div className="people-empty" role="status">{t.loading}</div>
      ) : stats ? (
        <>
          <div className="admin-kpis" aria-busy={loading}>
            <article className="admin-kpi admin-kpi-accent">
              <span>{t.revenue}</span>
              <strong>{money(stats.totals.revenue)}</strong>
              <small>{stats.totals.paid_count} {t.paid}</small>
            </article>
            <article className="admin-kpi">
              <span>{fill(t.period)}</span>
              <strong>{money(stats.totals.period_revenue)}</strong>
              <small>
                {change === null ? "—" : (change > 0 ? "▲ +" : change < 0 ? "▼ " : "") + change + "% "}
                {change === null ? "" : fill(t.vsPrevious)}
              </small>
            </article>
            <article className="admin-kpi">
              <span>{t.average}</span>
              <strong>{money(stats.totals.average_payment)}</strong>
              <small>{t.refunded}: {money(stats.totals.refunded_amount)} · {stats.totals.refunded_count} {t.refunds}</small>
            </article>
            <article className="admin-kpi">
              <span>{t.activeMemberships}</span>
              <strong>{stats.memberships.available ? stats.memberships.active : "—"}</strong>
              <small>
                {stats.memberships.available
                  ? stats.memberships.pending + " " + t.pending
                  : t.noMemberships}
              </small>
            </article>
          </div>

          <h3 className="admin-subtitle">{t.dailyRevenue} · {fill(t.period)}</h3>
          <DailyRevenueChart
            data={stats.revenue_by_day}
            language={language}
            money={money}
            emptyText={t.empty}
            paymentsWord={t.payments}
          />
          <button type="button" className="text-button payment-stats-table-toggle" onClick={() => setShowTable((v) => !v)} aria-expanded={showTable}>
            {t.tableView}
          </button>
          {showTable && (
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead><tr><th>{t.date}</th><th>{t.amount}</th><th>{t.count}</th></tr></thead>
                <tbody>
                  {stats.revenue_by_day.filter((row) => row.count > 0).map((row) => (
                    <tr key={row.date}>
                      <td>{formatLocalizedDate(new Date(row.date + "T00:00:00+05:00"), language, { dateStyle: "medium" })}</td>
                      <td>{money(row.revenue)}</td>
                      <td>{row.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="payment-stats-grid">
            <BreakdownList
              title={t.byMethod}
              rows={stats.revenue_by_method.map((row) => ({ ...row, label: methodLabel(row.label) }))}
              money={money}
              emptyText={t.noData}
              paymentsWord={t.payments}
            />
            <BreakdownList
              title={t.bySource}
              rows={stats.revenue_by_source.map((row) => ({ ...row, label: sourceLabel(row.label) }))}
              money={money}
              emptyText={t.noData}
              paymentsWord={t.payments}
            />
            <BreakdownList
              title={t.topItems}
              rows={stats.top_items}
              money={money}
              emptyText={t.noData}
              paymentsWord={t.payments}
            />
            {stats.memberships.available && (
              <BreakdownList
                title={t.byPlan}
                rows={stats.memberships.active_by_plan.map((row) => ({ label: row.plan_name, revenue: String(row.count), count: row.count }))}
                money={(value) => String(value)}
                emptyText={t.noData}
              />
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}

// Vertical bars, one per day. Single series -> one colour, no legend; the
// heading names it. Hover/focus shows the exact value (native tooltip).
function DailyRevenueChart(props: {
  data: PaymentStats["revenue_by_day"];
  language: Language;
  money: (value: string | number) => string;
  emptyText: string;
  paymentsWord: string;
}) {
  const { data, language, money } = props;
  const max = Math.max(0, ...data.map((row) => Number(row.revenue)));
  if (max <= 0) return <div className="admin-empty">{props.emptyText}</div>;

  const width = 720;
  const height = 180;
  const top = 18;
  const bottom = 22;
  const slot = width / data.length;
  const barWidth = Math.max(2, Math.min(18, slot - 2));
  const plotHeight = height - top - bottom;
  const labelEvery = Math.ceil(data.length / 8);
  const shortDate = (value: string) =>
    formatLocalizedDate(new Date(value + "T00:00:00+05:00"), language, { day: "numeric", month: "short" });

  return (
    <div className="payment-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Max ${money(max)}`} preserveAspectRatio="none">
        <line x1="0" x2={width} y1={top + plotHeight} y2={top + plotHeight} className="payment-chart-axis" />
        <line x1="0" x2={width} y1={top} y2={top} className="payment-chart-grid" />
        <text x="0" y={top - 6} className="payment-chart-label">{money(max)}</text>
        {data.map((row, index) => {
          const value = Number(row.revenue);
          const barHeight = value > 0 ? Math.max(2, (value / max) * plotHeight) : 0;
          const x = index * slot + (slot - barWidth) / 2;
          return (
            <g key={row.date} tabIndex={value > 0 ? 0 : -1} className="payment-chart-bar">
              <title>{shortDate(row.date)}: {money(value)} · {row.count} {props.paymentsWord}</title>
              {/* invisible hit target taller than the bar */}
              <rect className="payment-chart-hit" x={index * slot} y={top} width={slot} height={plotHeight} />
              {barHeight > 0 && (
                <rect className="payment-chart-fill" x={x} y={top + plotHeight - barHeight} width={barWidth} height={barHeight} rx="2" />
              )}
              {index % labelEvery === 0 && (
                <text x={index * slot + slot / 2} y={height - 6} textAnchor="middle" className="payment-chart-label">
                  {shortDate(row.date)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function BreakdownList(props: {
  title: string;
  rows: { label: string; revenue: string; count: number }[];
  money: (value: string | number) => string;
  emptyText: string;
  paymentsWord?: string;
}) {
  const max = Math.max(0, ...props.rows.map((row) => Number(row.revenue)));
  return (
    <div className="payment-breakdown">
      <h3 className="admin-subtitle">{props.title}</h3>
      {props.rows.length === 0 ? (
        <div className="admin-empty">{props.emptyText}</div>
      ) : (
        <div className="admin-occupancy">
          {props.rows.map((row) => (
            <div className="admin-occupancy-row payment-breakdown-row" key={row.label}>
              <div className="admin-occupancy-name">
                {row.label}
                {props.paymentsWord && <span>{row.count} {props.paymentsWord}</span>}
              </div>
              <div className="admin-bar" aria-hidden="true">
                <div style={{ width: max > 0 ? `${(Number(row.revenue) / max) * 100}%` : "0%" }} />
              </div>
              <div className="admin-occupancy-value">{props.money(row.revenue)}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
