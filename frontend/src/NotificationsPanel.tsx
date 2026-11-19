// Notifications page and the unread counter for the sidebar (owner: Nazym, Week 12).
// Shows booking, cancellation, payment and schedule-change notifications with
// read / unread status. Data comes from /api/notifications (backend/app/notifications.py).
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { Language } from "./types";
import "./notifications.css";

const API_ROOT = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const REFRESH_EVERY_MS = 20_000;

type NotificationKind = "booking_confirmed" | "booking_cancelled" | "payment_confirmed" | "class_changed" | "other";

interface AppNotification {
  id: number;
  kind: NotificationKind;
  class_title: string;
  class_starts_at: string | null;
  amount: string | number | null;
  is_read: boolean;
  created_at: string | null;
  title?: string;
  message?: string;
}

const labels = {
  en: {
    title: "Notifications", intro: "Updates about your bookings, payments and class schedule.",
    unread: "unread", allRead: "All caught up", markAll: "Mark all as read", markOne: "Mark as read",
    emptyTitle: "No notifications yet", emptyHint: "Book a class and your confirmation will appear here.",
    loadError: "Could not load notifications.", newLabel: "New",
    booking_confirmed: "Booking confirmed", booking_cancelled: "Booking cancelled",
    payment_confirmed: "Payment received", class_changed: "Schedule changed",
    other: "Notification",
    startsAt: "Starts", toastView: "View", toastClose: "Close", toastFallback: "You have new notifications", amount: "Amount",
  },
  ru: {
    title: "Уведомления", intro: "Новости о ваших бронированиях, оплатах и расписании.",
    unread: "непрочитанных", allRead: "Всё прочитано", markAll: "Прочитать все", markOne: "Прочитано",
    emptyTitle: "Уведомлений пока нет", emptyHint: "Запишитесь на занятие, и подтверждение появится здесь.",
    loadError: "Не удалось загрузить уведомления.", newLabel: "Новое",
    booking_confirmed: "Бронирование подтверждено", booking_cancelled: "Бронирование отменено",
    payment_confirmed: "Оплата получена", class_changed: "Расписание изменено",
    other: "Уведомление",
    startsAt: "Начало", toastView: "Открыть", toastClose: "Закрыть", toastFallback: "У вас новые уведомления", amount: "Сумма",
  },
  kk: {
    title: "Хабарламалар", intro: "Брондау, төлем және сабақ кестесі туралы жаңалықтар.",
    unread: "оқылмаған", allRead: "Барлығы оқылды", markAll: "Барлығын оқу", markOne: "Оқылды",
    emptyTitle: "Әзірге хабарлама жоқ", emptyHint: "Сабаққа жазылыңыз, растау осы жерде шығады.",
    loadError: "Хабарламаларды жүктеу мүмкін болмады.", newLabel: "Жаңа",
    booking_confirmed: "Брондау расталды", booking_cancelled: "Брондаудан бас тартылды",
    payment_confirmed: "Төлем қабылданды", class_changed: "Сабақ кестесі өзгерді",
    other: "Хабарлама",
    startsAt: "Басталуы", toastView: "Ашу", toastClose: "Жабу", toastFallback: "Сізде жаңа хабарламалар бар", amount: "Сомасы",
  },
} satisfies Record<Language, Record<string, string>>;

/** Page title for the sidebar and the page header. */
export function notificationsTitle(language: Language): string {
  return labels[language].title;
}

async function request<T>(path: string, token: string, method = "GET"): Promise<T> {
  const response = await fetch(API_ROOT + path, {
    method,
    headers: { Authorization: "Bearer " + token },
  });
  if (!response.ok) throw new Error(String(response.status));
  return (await response.json()) as T;
}

/**
 * Unread counter for the sidebar badge. Reloads every 20 seconds and whenever
 * `refreshKey` changes (App passes the current page, so it updates on navigation).
 */
export function useUnreadNotifications(token: string, refreshKey: string): [number, () => void] {
  const [unread, setUnread] = useState(0);

  const refresh = useCallback(() => {
    if (!token) {
      setUnread(0);
      return;
    }
    request<{ unread: number }>("/api/notifications/me/unread-count", token)
      .then((result) => setUnread(result.unread))
      .catch(() => setUnread(0));
  }, [token]);

  useEffect(() => {
    refresh();
    if (!token) return;
    const timer = window.setInterval(refresh, REFRESH_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [refresh, refreshKey, token]);

  return [unread, refresh];
}

function formatDate(iso: string, language: Language): string {
  const locale = language === "en" ? "en-GB" : language === "ru" ? "ru-RU" : "kk-KZ";
  return new Date(iso).toLocaleString(locale, {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

function KindIcon({ kind }: { kind: NotificationKind }) {
  const paths: Record<NotificationKind, ReactNode> = {
    booking_confirmed: <path d="m6 12.5 4 4 8-9" />,
    booking_cancelled: <path d="M7 7l10 10M17 7 7 17" />,
    payment_confirmed: <><rect x="3" y="6" width="18" height="13" rx="2" /><path d="M3 10.5h18M7 15h4" /></>,
    class_changed: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
    other: <><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5M12 8h.01" /></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[kind]}</svg>;
}

export default function NotificationsPanel(props: { token: string; language: Language; onChange?: () => void }) {
  const t = labels[props.language];
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const [error, setError] = useState("");
  const unreadCount = (items ?? []).filter((item) => !item.is_read).length;
  const { onChange } = props;

  const load = useCallback(async () => {
    try {
      setItems(await request<AppNotification[]>("/api/notifications/me", props.token));
      setError("");
    } catch {
      setError(t.loadError);
    }
  }, [props.token, t.loadError]);

  // Load on open, then check for new notifications every 20 seconds.
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), REFRESH_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  async function markOne(id: number) {
    try {
      const updated = await request<AppNotification>(`/api/notifications/${id}/read`, props.token, "PATCH");
      setItems((current) => (current ?? []).map((item) => (item.id === id ? updated : item)));
      onChange?.();
    } catch {
      setError(t.loadError);
    }
  }

  async function markAll() {
    try {
      await request("/api/notifications/me/read-all", props.token, "PATCH");
      setItems((current) => (current ?? []).map((item) => ({ ...item, is_read: true })));
      onChange?.();
    } catch {
      setError(t.loadError);
    }
  }

  return (
    <section className="notifications-page" aria-labelledby="notifications-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker"><span>01</span> / {t.title}</div>
          <h2 id="notifications-title">{t.title}<span className="heading-period">.</span></h2>
          <p>{t.intro}</p>
        </div>
        {items && items.length > 0 && (
          <div className="notifications-summary">
            <span className={unreadCount > 0 ? "notifications-count has-unread" : "notifications-count"}>
              {unreadCount > 0 ? `${unreadCount} ${t.unread}` : t.allRead}
            </span>
            {unreadCount > 0 && (
              <button type="button" className="outline-button notifications-mark-all" onClick={() => void markAll()}>
                {t.markAll}<span aria-hidden="true">✓</span>
              </button>
            )}
          </div>
        )}
      </div>

      {error && <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{error}</div>}

      {items && items.length === 0 ? (
        <div className="dashboard-empty">
          <span className="empty-symbol" aria-hidden="true">✳</span>
          <strong>{t.emptyTitle}</strong>
          <span>{t.emptyHint}</span>
        </div>
      ) : (
        <ul className="notification-cards">
          {(items ?? []).map((item) => (
            <li key={item.id} className={`notification-card kind-${item.kind}${item.is_read ? "" : " is-unread"}`}>
              <span className="notification-icon"><KindIcon kind={item.kind} /></span>
              <div className="notification-main">
                <div className="notification-title-row">
                  <strong>{item.kind === "other" ? item.title || t.other : t[item.kind]}</strong>
                  {!item.is_read && <span className="notification-new">{t.newLabel}</span>}
                </div>
                {(item.class_title || item.message) && (
                  <span className="notification-class">{item.class_title || item.message}</span>
                )}
                <div className="notification-meta">
                  {item.class_starts_at && <span>{t.startsAt}: {formatDate(item.class_starts_at, props.language)}</span>}
                  {item.amount !== null && <span>{t.amount}: {Number(item.amount).toLocaleString("ru-RU")} ₸</span>}
                </div>
              </div>
              <div className="notification-side">
                {item.created_at && <time dateTime={item.created_at}>{formatDate(item.created_at, props.language)}</time>}
                {!item.is_read && (
                  <button type="button" className="text-button notification-read" onClick={() => void markOne(item.id)}>{t.markOne}</button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const TOAST_VISIBLE_MS = 5_000;

/**
 * Pop-up shown for 5 seconds in the top-right corner (owner: Nazym).
 * It appears when the user opens the dashboard with unread notifications,
 * or when a new notification arrives on any page. Not shown on the
 * Notifications page itself. No sound: these updates are not urgent.
 *
 * Each notification is shown only ONCE: the id of the last shown
 * notification is remembered per user in the browser (localStorage),
 * so returning to the dashboard or reloading the page does not repeat it.
 */
function lastShownKey(userId: number): string {
  return "gym-notification-toast-last-" + userId;
}

function readLastShown(userId: number): number {
  try {
    return Number(localStorage.getItem(lastShownKey(userId))) || 0;
  } catch {
    return 0;
  }
}

function saveLastShown(userId: number, id: number): void {
  try {
    localStorage.setItem(lastShownKey(userId), String(id));
  } catch {
    // Storage can be blocked (private mode); the toast then simply may repeat.
  }
}

export function NotificationToast(props: {
  token: string;
  userId: number;
  language: Language;
  page: string;
  unread: number;
  onOpen: () => void;
}) {
  const t = labels[props.language];
  const [toast, setToast] = useState<AppNotification | null>(null);
  const [extra, setExtra] = useState(0);
  const previousUnread = useRef(0);
  const previousPage = useRef("");

  useEffect(() => {
    const openedDashboard = props.page === "dashboard" && previousPage.current !== "dashboard";
    const newArrived = props.unread > previousUnread.current;
    previousPage.current = props.page;
    previousUnread.current = props.unread;
    if (!props.token || props.unread === 0 || props.page === "notifications") return;
    if (!openedDashboard && !newArrived) return;

    // Show the newest unread notification; "+N" if there are more.
    request<AppNotification[]>("/api/notifications/me", props.token)
      .then((items) => {
        // Only notifications that were never shown in a toast before.
        const lastShown = readLastShown(props.userId);
        const fresh = items.filter((item) => !item.is_read && item.id > lastShown);
        if (fresh.length === 0) return;
        setToast(fresh[0]);
        setExtra(fresh.length - 1);
        saveLastShown(props.userId, Math.max(...fresh.map((item) => item.id)));
      })
      .catch(() => undefined);
  }, [props.page, props.token, props.unread, props.userId]);

  // Hide automatically after 5 seconds.
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), TOAST_VISIBLE_MS);
    return () => window.clearTimeout(timer);
  }, [toast]);

  if (!toast || props.page === "notifications") return null;

  return (
    <div className={`notification-toast kind-${toast.kind}`} role="status" aria-live="polite">
      <span className="notification-icon"><KindIcon kind={toast.kind} /></span>
      <button type="button" className="notification-toast-body" onClick={() => { setToast(null); props.onOpen(); }}>
        <strong>{toast.kind === "other" ? toast.title || t.other : t[toast.kind]}{extra > 0 && <span className="notification-toast-more">+{extra}</span>}</strong>
        <span>{toast.class_title || toast.message || t.toastFallback}</span>
        <small>{t.toastView} →</small>
      </button>
      <button type="button" className="notification-toast-close" aria-label={t.toastClose} onClick={() => setToast(null)}>×</button>
      <span className="notification-toast-timer" aria-hidden="true" />
    </div>
  );
}
