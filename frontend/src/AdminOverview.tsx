// Admin overview panel: KPIs, class occupancy and all bookings.
// Owner: Nazym (Admin area, Week 11). Data comes from GET /api/admin/overview
// and GET /api/admin/bookings, which are admin-only on the backend.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, clearReadCache } from "./api";
import type { AdminBookingRecord, AdminOverviewData, Language } from "./types";
import { formatLocalizedDate } from "./dateFormat";
import "./admin-overview.css";

type StatusFilter = "" | "booked" | "cancelled";

const labels = {
  en: {
    title: "Overview", admin: "Admin", users: "Users", members: "Members", trainerRole: "Trainers", staff: "Staff", admins: "Admins",
    trainers: "Trainers", classes: "Classes", activeBookings: "Active bookings",
    cancelled: "cancelled", occupancy: "Occupancy", places: "places booked",
    classOccupancy: "Class occupancy", allBookings: "All bookings", all: "All",
    booked: "Booked", cancelledStatus: "Cancelled", member: "Member", gymClass: "Class",
    trainer: "Trainer", date: "Class date", status: "Status", refresh: "Refresh",
    empty: "No data yet.", loadError: "Could not load admin data.",
    loading: "Loading admin data…",
  },
  ru: {
    title: "Обзор", admin: "Администратор", users: "Пользователи", members: "Участники", trainerRole: "Тренеры", staff: "Персонал", admins: "Админы",
    trainers: "Тренеры", classes: "Занятия", activeBookings: "Активные брони",
    cancelled: "отменено", occupancy: "Заполненность", places: "мест занято",
    classOccupancy: "Заполненность занятий", allBookings: "Все бронирования", all: "Все",
    booked: "Забронировано", cancelledStatus: "Отменено", member: "Участник", gymClass: "Занятие",
    trainer: "Тренер", date: "Дата занятия", status: "Статус", refresh: "Обновить",
    empty: "Пока нет данных.", loadError: "Не удалось загрузить данные администратора.",
    loading: "Загрузка данных администратора…",
  },
  kk: {
    title: "Шолу", admin: "Әкімші", users: "Пайдаланушылар", members: "Мүшелер", trainerRole: "Жаттықтырушылар", staff: "Қызметкерлер", admins: "Әкімшілер",
    trainers: "Жаттықтырушылар", classes: "Сабақтар", activeBookings: "Белсенді брондар",
    cancelled: "бас тартылған", occupancy: "Толымдылық", places: "орын бос емес",
    classOccupancy: "Сабақтардың толымдылығы", allBookings: "Барлық брондар", all: "Барлығы",
    booked: "Брондалған", cancelledStatus: "Бас тартылған", member: "Мүше", gymClass: "Сабақ",
    trainer: "Жаттықтырушы", date: "Сабақ күні", status: "Күйі", refresh: "Жаңарту",
    empty: "Әзірге дерек жоқ.", loadError: "Әкімші деректерін жүктеу мүмкін болмады.",
    loading: "Әкімші деректері жүктелуде…",
  },
} satisfies Record<Language, Record<string, string>>;

function formatDate(iso: string, language: Language): string {
  return formatLocalizedDate(new Date(iso), language, {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

export default function AdminOverview(props: {
  token: string;
  language: Language;
  view: "dashboard" | "bookings";
}) {
  const t = labels[props.language];
  const loadErrorRef = useRef(t.loadError);
  loadErrorRef.current = t.loadError;
  const [overview, setOverview] = useState<AdminOverviewData | null>(null);
  const [bookings, setBookings] = useState<AdminBookingRecord[]>([]);
  const [filter, setFilter] = useState<StatusFilter>("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      if (props.view === "dashboard") {
        setOverview(await api.adminOverview(props.token));
      } else {
        setBookings(await api.adminBookings(props.token, filter));
      }
      setError("");
    } catch {
      setError(loadErrorRef.current);
    } finally {
      setLoading(false);
    }
  }, [filter, props.token, props.view]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="management-section admin-overview">
      <div className="management-heading">
        <div>
          <div className="section-kicker"><span>00</span> / {t.admin}</div>
          <h2>{props.view === "dashboard" ? t.title : t.allBookings}<span className="heading-period">.</span></h2>
        </div>
        <button type="button" className="admin-refresh" onClick={() => { clearReadCache(); void load(); }}>{t.refresh} ↻</button>
      </div>

      {error && <div className="admin-error" role="alert">{error}</div>}
      {loading && <div className="admin-empty" role="status">{t.loading}</div>}

      {props.view === "dashboard" && overview && (
        <>
          <div className="admin-kpis">
            <div className="admin-kpi">
              <span>{t.users}</span>
              <strong>{overview.total_users}</strong>
              <small>
                {t.members}: {overview.users_by_role.member} · {t.trainerRole}: {overview.users_by_role.trainer} · {t.staff}: {overview.users_by_role.staff} ·{" "}
                {t.admins}: {overview.users_by_role.admin}
              </small>
            </div>
            <div className="admin-kpi">
              <span>{t.classes}</span>
              <strong>{overview.total_classes}</strong>
              <small>{overview.total_trainers} {t.trainers.toLowerCase()}</small>
            </div>
            <div className="admin-kpi">
              <span>{t.activeBookings}</span>
              <strong>{overview.active_bookings}</strong>
              <small>{overview.cancelled_bookings} {t.cancelled}</small>
            </div>
            <div className="admin-kpi admin-kpi-accent">
              <span>{t.occupancy}</span>
              <strong>{overview.occupancy_percent}%</strong>
              <small>
                {overview.total_capacity > 0
                  ? Math.round((overview.occupancy_percent * overview.total_capacity) / 100)
                  : 0}{" "}
                / {overview.total_capacity} {t.places}
              </small>
            </div>
          </div>

          <h3 className="admin-subtitle">{t.classOccupancy}</h3>
          {overview.classes.length === 0 ? <div className="admin-empty">{t.empty}</div> : (
            <div className="admin-occupancy">
              {overview.classes.map((item) => (
                <div className="admin-occupancy-row" key={item.id}>
                  <div className="admin-occupancy-name">
                    <strong>{item.title}</strong>
                    <span>{item.trainer} · {formatDate(item.starts_at, props.language)}</span>
                  </div>
                  <div className="admin-bar" aria-hidden="true">
                    <div style={{ width: Math.min(item.occupancy_percent, 100) + "%" }} />
                  </div>
                  <div className="admin-occupancy-value">
                    {item.booked_count}/{item.capacity} · {item.occupancy_percent}%
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {props.view === "bookings" && (
        <>
          <div className="admin-bookings-heading">
            <h3 className="admin-subtitle">{t.allBookings}</h3>
            <div className="admin-filter" role="group" aria-label={t.status}>
              {(["", "booked", "cancelled"] as StatusFilter[]).map((value) => (
                <button
                  type="button"
                  key={value || "all"}
                  className={filter === value ? "selected" : ""}
                  onClick={() => setFilter(value)}
                >
                  {value === "" ? t.all : value === "booked" ? t.booked : t.cancelledStatus}
                </button>
              ))}
            </div>
          </div>
          {bookings.length === 0 ? <div className="admin-empty">{t.empty}</div> : (
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>{t.member}</th><th>{t.gymClass}</th><th>{t.trainer}</th>
                    <th>{t.date}</th><th>{t.status}</th>
                  </tr>
                </thead>
                <tbody>
                  {bookings.map((booking) => (
                    <tr key={booking.id}>
                      <td><strong>{booking.member_name}</strong><span>{booking.member_email}</span></td>
                      <td>{booking.class_title}</td>
                      <td>{booking.trainer}</td>
                      <td>{formatDate(booking.class_starts_at, props.language)}</td>
                      <td>
                        <span className={"admin-status admin-status-" + booking.status}>
                          {booking.status === "booked" ? t.booked : t.cancelledStatus}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
