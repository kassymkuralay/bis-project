// Notifications page and the unread counter for the sidebar (owner: Nazym, Week 12).
// Shows booking, cancellation, payment and schedule-change notifications with
// read / unread status. Data comes from /api/notifications (backend/app/notifications.py).
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, ApiError } from "./api";
import type { AppNotification, Language, NotificationKind } from "./types";
import { formatLocalizedDate } from "./dateFormat";
import ActionIcon from "./ActionIcon";
import "./notifications.css";

const REFRESH_EVERY_MS = 60_000;

const labels = {
  en: {
    title: "Notifications", intro: "Updates about your bookings, payments and class schedule.",
    unread: "unread", allRead: "All caught up", markAll: "Mark all as read", markOne: "Mark as read",
    emptyTitle: "No notifications yet", emptyHint: "Book a class and your confirmation will appear here.",
    loadError: "Could not load notifications.", newLabel: "New",
    loading: "Loading notifications…", retry: "Retry",
    booking_confirmed: "Booking confirmed", booking_cancelled: "Booking cancelled",
    guest_pass_redeemed: "Your guest pass was used",
    payment_confirmed: "Payment received", class_changed: "Schedule changed",
    payment_refunded: "Payment refunded", payment_failed: "Payment failed",
    membership_purchased: "Membership purchased", membership_upgraded: "Membership upgraded",
    membership_downgrade_scheduled: "Membership downgrade scheduled",
    membership_plan_change_cancelled: "Scheduled plan change cancelled",
    membership_renewed: "Membership renewed", membership_cancelled: "Membership cancellation scheduled",
    membership_reactivated: "Membership reactivated", membership_expiration_reminder: "Membership expires soon",
    membership_expired: "Membership expired", membership_plan_change_applied: "Scheduled plan change applied",
    other: "Notification",
    startsAt: "Starts", toastView: "View", toastClose: "Close", toastFallback: "You have new notifications", amount: "Amount",
  },
  ru: {
    title: "Уведомления", intro: "Новости о ваших бронированиях, оплатах и расписании.",
    unread: "непрочитанных", allRead: "Всё прочитано", markAll: "Прочитать все", markOne: "Прочитано",
    emptyTitle: "Уведомлений пока нет", emptyHint: "Запишитесь на занятие, и подтверждение появится здесь.",
    loadError: "Не удалось загрузить уведомления.", newLabel: "Новое",
    loading: "Загрузка уведомлений…", retry: "Повторить",
    booking_confirmed: "Бронирование подтверждено", booking_cancelled: "Бронирование отменено",
    guest_pass_redeemed: "Ваш гостевой пропуск использован",
    payment_confirmed: "Оплата получена", class_changed: "Расписание изменено",
    payment_refunded: "Платёж возвращён", payment_failed: "Ошибка оплаты",
    membership_purchased: "Абонемент приобретён", membership_upgraded: "План абонемента улучшен",
    membership_downgrade_scheduled: "Понижение плана запланировано",
    membership_plan_change_cancelled: "Запланированная смена отменена",
    membership_renewed: "Абонемент продлён", membership_cancelled: "Отмена абонемента запланирована",
    membership_reactivated: "Абонемент возобновлён", membership_expiration_reminder: "Скоро закончится абонемент",
    membership_expired: "Срок абонемента истёк", membership_plan_change_applied: "Запланированный план активирован",
    other: "Уведомление",
    startsAt: "Начало", toastView: "Открыть", toastClose: "Закрыть", toastFallback: "У вас новые уведомления", amount: "Сумма",
  },
  kk: {
    title: "Хабарламалар", intro: "Брондау, төлем және сабақ кестесі туралы жаңалықтар.",
    unread: "оқылмаған", allRead: "Барлығы оқылды", markAll: "Барлығын оқу", markOne: "Оқылды",
    emptyTitle: "Әзірге хабарлама жоқ", emptyHint: "Сабаққа жазылыңыз, растау осы жерде шығады.",
    loadError: "Хабарламаларды жүктеу мүмкін болмады.", newLabel: "Жаңа",
    loading: "Хабарламалар жүктелуде…", retry: "Қайталау",
    booking_confirmed: "Брондау расталды", booking_cancelled: "Брондаудан бас тартылды",
    guest_pass_redeemed: "Қонақ билетіңіз пайдаланылды",
    payment_confirmed: "Төлем қабылданды", class_changed: "Сабақ кестесі өзгерді",
    payment_refunded: "Төлем қайтарылды", payment_failed: "Төлем сәтсіз аяқталды",
    membership_purchased: "Абонемент сатып алынды", membership_upgraded: "Абонемент жоспары жақсартылды",
    membership_downgrade_scheduled: "Жоспарды төмендету жоспарланды",
    membership_plan_change_cancelled: "Жоспарланған өзгеріс тоқтатылды",
    membership_renewed: "Абонемент ұзартылды", membership_cancelled: "Абонементтен бас тарту жоспарланды",
    membership_reactivated: "Абонемент қайта белсенді болды", membership_expiration_reminder: "Абонемент мерзімі жақында бітеді",
    membership_expired: "Абонемент мерзімі аяқталды", membership_plan_change_applied: "Жоспарланған жоспар іске қосылды",
    other: "Хабарлама",
    startsAt: "Басталуы", toastView: "Ашу", toastClose: "Жабу", toastFallback: "Сізде жаңа хабарламалар бар", amount: "Сомасы",
  },
} satisfies Record<Language, Record<string, string>>;

/** Page title for the sidebar and the page header. */
export function notificationsTitle(language: Language): string {
  return labels[language].title;
}

/**
 * Unread counter for the sidebar badge. Polls only while the tab is visible,
 * refreshes when the user returns, and keeps the last good count on network errors.
 */
export function useUnreadNotifications(token: string, refreshKey: string): [number, () => void] {
  const [unread, setUnread] = useState(0);
  const requestVersion = useRef(0);

  const refresh = useCallback(() => {
    const requestId = ++requestVersion.current;
    if (!token) {
      setUnread(0);
      return;
    }
    api.unreadNotificationCount(token)
      .then((result) => {
        if (requestId === requestVersion.current) setUnread(result.unread);
      })
      // A transient API failure must not make existing unread notifications disappear.
      .catch((reason: unknown) => {
        if (reason instanceof ApiError && reason.status === 401 && requestId === requestVersion.current) {
          setUnread(0);
        }
      });
  }, [token]);

  useEffect(() => {
    refresh();
    if (!token) return;
    const refreshIfVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    const timer = window.setInterval(refreshIfVisible, REFRESH_EVERY_MS);
    window.addEventListener("focus", refreshIfVisible);
    document.addEventListener("visibilitychange", refreshIfVisible);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refreshIfVisible);
      document.removeEventListener("visibilitychange", refreshIfVisible);
    };
  }, [refresh, refreshKey, token]);

  return [unread, refresh];
}

function formatDate(iso: string, language: Language): string {
  return formatLocalizedDate(new Date(iso), language, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

function KindIcon({ kind }: { kind: NotificationKind }) {
  const paths: Record<NotificationKind, ReactNode> = {
    booking_confirmed: <path d="m6 12.5 4 4 8-9" />,
    booking_cancelled: <path d="M7 7l10 10M17 7 7 17" />,
    guest_pass_redeemed: <><path d="M4 7h16v13H4z" /><path d="M8 7V5a4 4 0 0 1 8 0v2" /><path d="m9 13 2 2 4-4" /></>,
    payment_confirmed: <><rect x="3" y="6" width="18" height="13" rx="2" /><path d="M3 10.5h18M7 15h4" /></>,
    payment_refunded: <><path d="M4 7v5h5M20 17v-5h-5" /><path d="M5.5 12a7 7 0 0 1 12-4L20 11M4 13l2.5 3a7 7 0 0 0 12-4" /></>,
    payment_failed: <><rect x="3" y="6" width="18" height="13" rx="2" /><path d="M3 10.5h18M12 13v3M12 18h.01" /></>,
    class_changed: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
    membership_purchased: <><circle cx="12" cy="12" r="8.5" /><path d="m8 12 2.5 2.5L16 9" /></>,
    membership_upgraded: <><path d="M12 19V5m-5 5 5-5 5 5" /><path d="M5 19h14" /></>,
    membership_downgrade_scheduled: <><path d="M12 5v14m-5-5 5 5 5-5" /><path d="M5 5h14" /></>,
    membership_plan_change_cancelled: <><path d="M7 7l10 10M17 7 7 17" /><circle cx="12" cy="12" r="8.5" /></>,
    membership_renewed: <><path d="M20 7v5h-5M4 17v-5h5" /><path d="M5.5 10a7 7 0 0 1 12-3L20 12M4 12l2.5 5a7 7 0 0 0 12-3" /></>,
    membership_cancelled: <><circle cx="12" cy="12" r="8.5" /><path d="M8 12h8" /></>,
    membership_reactivated: <><circle cx="12" cy="12" r="8.5" /><path d="m8 12 2.5 2.5L16 9" /></>,
    membership_expiration_reminder: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3 2M8 3h8" /></>,
    membership_expired: <><circle cx="12" cy="12" r="8.5" /><path d="M8 12h8M12 8v8" /></>,
    membership_plan_change_applied: <><path d="M4 12h16" /><path d="m13 5 7 7-7 7" /><path d="M4 5v14" /></>,
    other: <><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5M12 8h.01" /></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[kind]}</svg>;
}

export default function NotificationsPanel(props: { token: string; language: Language; onChange?: () => void }) {
  const t = labels[props.language];
  const translationsRef = useRef(t);
  translationsRef.current = t;
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const hasLoadedRef = useRef(false);
  const unreadCount = (items ?? []).filter((item) => !item.is_read).length;
  const { onChange } = props;

  const load = useCallback(async () => {
    if (!hasLoadedRef.current) setLoading(true);
    try {
      setItems(await api.notifications(props.token));
      hasLoadedRef.current = true;
      setError("");
    } catch {
      setError(translationsRef.current.loadError);
    } finally {
      // Always leave the first-load state, otherwise the list never appears.
      setLoading(false);
    }
  }, [props.token]);

  // Load on open, then poll at a modest interval while visible. Refresh on return.
  useEffect(() => {
    void load();
    const refreshIfVisible = () => {
      if (document.visibilityState === "visible") void load();
    };
    const timer = window.setInterval(refreshIfVisible, REFRESH_EVERY_MS);
    window.addEventListener("focus", refreshIfVisible);
    document.addEventListener("visibilitychange", refreshIfVisible);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refreshIfVisible);
      document.removeEventListener("visibilitychange", refreshIfVisible);
    };
  }, [load]);

  async function markOne(id: number) {
    try {
      const updated = await api.markNotificationRead(props.token, id);
      setItems((current) => (current ?? []).map((item) => (item.id === id ? updated : item)));
      onChange?.();
    } catch {
      setError(t.loadError);
    }
  }

  async function markAll() {
    try {
      await api.markAllNotificationsRead(props.token);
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
          <div className="section-kicker">{t.title}</div>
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
                {t.markAll}<ActionIcon name="check" />
              </button>
            )}
          </div>
        )}
      </div>

      {error && <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{error}</div>}

      {loading && <div className="dashboard-empty" role="status">{t.loading}</div>}
      {error && !loading && <button type="button" className="outline-button" onClick={() => void load()}>{t.retry}</button>}

      {!loading && items && items.length === 0 ? (
        <div className="dashboard-empty">
          <strong>{t.emptyTitle}</strong>
          <span>{t.emptyHint}</span>
        </div>
      ) : !loading && items && items.length > 0 ? (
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
      ) : null}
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
    api.notifications(props.token)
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
        <small>{t.toastView}<ActionIcon name="forward" /></small>
      </button>
      <button type="button" className="notification-toast-close" aria-label={t.toastClose} onClick={() => setToast(null)}>×</button>
      <span className="notification-toast-timer" aria-hidden="true" />
    </div>
  );
}
