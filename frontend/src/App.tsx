import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, MouseEvent } from "react";
import { api, ApiError } from "./api";
import AppLayout from "./AppLayout";
import type { AppPage, NavigationItem } from "./AppLayout";
import ClassesPage from "./ClassesPage";
import ClassDetailsModal from "./ClassDetailsModal";
import AdminOverview from "./AdminOverview";
import AdminPayments from "./AdminPayments";
import DashboardPage from "./DashboardPage";
import MemberBookingsPage from "./MemberBookingsPage";
import MemberPaymentsPage from "./MemberPaymentsPage";
import FeedbackPage from "./FeedbackPage";
import NotificationsPanel, { NotificationToast, notificationsTitle, useUnreadNotifications } from "./NotificationsPanel";
import { messages } from "./i18n";
import type {
  AuthResult,
  AuthMode,
  Booking,
  ClassDraft,
  GymClass,
  Language,
  MyBookingPayment,
  PaymentHistoryItem,
  Role,
  Trainer,
  TrainerDraft,
  User,
} from "./types";

type PersonDraft = { name: string; email: string; password: string; role: Role };

const TOKEN_KEY = "gym-booking-token";
const LANGUAGE_KEY = "gym-booking-language";
const appPagePath: Record<AppPage, string> = {
  dashboard: "/dashboard",
  classes: "/classes",
  bookings: "/bookings",
  profile: "/account",
  trainers: "/trainers",
  manageClasses: "/manage/classes",
  users: "/admin/users",
  adminBookings: "/admin/bookings",
  payments: "/payments",
  adminPayments: "/admin/payments",
  notifications: "/notifications",
  support: "/support",
};
const emptyClass: ClassDraft = {
  title: "",
  description: "",
  trainer: "",
  trainer_id: null,
  starts_at: "",
  duration_minutes: 45,
  capacity: 12,
  location: "",
  price: 3000,
};

function localDateTime(isoDate: string): string {
  const date = new Date(isoDate);
  const pad = (value: number) => String(value).padStart(2, "0");
  return (
    date.getFullYear() +
    "-" +
    pad(date.getMonth() + 1) +
    "-" +
    pad(date.getDate()) +
    "T" +
    pad(date.getHours()) +
    ":" +
    pad(date.getMinutes())
  );
}

function localDateKey(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "";
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function pageFromPath(pathname: string, hash = ""): AppPage {
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  if (normalizedPath === "/classes" || normalizedPath === "/schedule") return "classes";
  if (normalizedPath === "/bookings") return "bookings";
  if (normalizedPath === "/account" || normalizedPath === "/profile") return "profile";
  if (normalizedPath === "/trainers") return "trainers";
  if (normalizedPath === "/manage/classes" || normalizedPath === "/manage-classes") return "manageClasses";
  if (normalizedPath === "/admin/users" || normalizedPath === "/users") return "users";
  if (normalizedPath === "/admin/bookings") return "adminBookings";
  if (normalizedPath === "/payments") return "payments";
  if (normalizedPath === "/admin/payments") return "adminPayments";
  if (normalizedPath === "/notifications") return "notifications";
  if (normalizedPath === "/support" || normalizedPath === "/feedback") return "support";
  if (normalizedPath === "/dashboard" || normalizedPath === "/") {
    if (hash === "#schedule") return "classes";
    if (hash === "#studio-tools") return "manageClasses";
    return "dashboard";
  }
  return "dashboard";
}

function localizeStoredMessage(message: string, from: Language, to: Language): string {
  if (!message || from === to) return message;
  const source = messages[from];
  const target = messages[to];
  const keys = Object.keys(messages.en) as (keyof typeof messages.en)[];

  for (const key of keys) {
    if (message === source[key]) return target[key];
  }

  const dynamicPrefixKeys = ["bookingSuccess", "cancellationSuccess", "welcome"] as const;
  for (const key of dynamicPrefixKeys) {
    if (message.startsWith(source[key])) {
      return target[key] + message.slice(source[key].length);
    }
  }
  return message;
}

function App() {
  const [language, setLanguage] = useState<Language>(() =>
    (() => {
      const savedLanguage = localStorage.getItem(LANGUAGE_KEY);
      return savedLanguage === "ru" || savedLanguage === "kk" ? savedLanguage : "en";
    })(),
  );
  const languageRef = useRef(language);
  const previousLanguageRef = useRef(language);
  languageRef.current = language;
  const [page, setPage] = useState<AppPage>(() => pageFromPath(window.location.pathname, window.location.hash));
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) ?? "");
  const [user, setUser] = useState<User | null>(null);
  const [classes, setClasses] = useState<GymClass[]>([]);
  const [trainers, setTrainers] = useState<Trainer[]>([]);
  const [trainersLoading, setTrainersLoading] = useState(false);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [bookingsLoading, setBookingsLoading] = useState(false);
  const [payments, setPayments] = useState<MyBookingPayment[]>([]);
  const [paymentHistory, setPaymentHistory] = useState<PaymentHistoryItem[]>([]);
  const [paymentHistoryLoading, setPaymentHistoryLoading] = useState(false);
  const [paymentHistoryError, setPaymentHistoryError] = useState("");
  const [users, setUsers] = useState<User[]>([]);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [search, setSearch] = useState("");
  const [classDateFilter, setClassDateFilter] = useState("");
  const [classTrainerFilter, setClassTrainerFilter] = useState("");
  const [classTypeFilter, setClassTypeFilter] = useState("");
  const [classSortOrder, setClassSortOrder] = useState<"asc" | "desc">("asc");
  const [selectedClass, setSelectedClass] = useState<GymClass | null>(null);
  const [classDetailsLoading, setClassDetailsLoading] = useState(false);
  const [classDetailsError, setClassDetailsError] = useState("");
  const [peopleSearch, setPeopleSearch] = useState("");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [classDraft, setClassDraft] = useState<ClassDraft>(emptyClass);
  const [personDraft, setPersonDraft] = useState<PersonDraft>({
    name: "",
    email: "",
    password: "",
    role: "staff",
  });
  const [editingClassId, setEditingClassId] = useState<number | null>(null);
  const [showClassForm, setShowClassForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [classesLoadError, setClassesLoadError] = useState("");
  const [authError, setAuthError] = useState("");
  const [notice, setNotice] = useState("");
  const [dashboardError, setDashboardError] = useState("");
  const [dashboardNotice, setDashboardNotice] = useState("");
  const [paymentNotice, setPaymentNotice] = useState("");
  const [profileDraft, setProfileDraft] = useState({ name: "", email: "" });
  const [profileEditing, setProfileEditing] = useState(false);
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profileNotice, setProfileNotice] = useState("");
  const [passwordDraft, setPasswordDraft] = useState({ current: "", next: "", confirm: "" });
  const [deactivationPassword, setDeactivationPassword] = useState("");
  const [securityBusy, setSecurityBusy] = useState(false);
  const [securityError, setSecurityError] = useState("");
  const [securityNotice, setSecurityNotice] = useState("");
  const [trainerDraft, setTrainerDraft] = useState<TrainerDraft>({
    full_name: "",
    specialization: "",
    experience: 0,
    description: "",
    email: "",
    phone: "",
  });
  const [editingTrainerId, setEditingTrainerId] = useState<number | null>(null);
  const [showTrainerForm, setShowTrainerForm] = useState(false);
  const [trainerBusy, setTrainerBusy] = useState(false);
  const [trainerError, setTrainerError] = useState("");
  const [trainerNotice, setTrainerNotice] = useState("");

  const t = messages[language];
  const isManager = user?.role === "staff" || user?.role === "admin";
  const isAdmin = user?.role === "admin";
  const pageTitle = page === "dashboard" ? t.dashboard
    : page === "classes" ? t.classes
      : page === "bookings" ? t.myBookings
        : page === "profile" ? t.myAccount
          : page === "trainers" ? t.trainers
            : page === "manageClasses" ? t.classEditor
              : page === "users" ? t.users
                : page === "adminBookings" ? t.allBookings
                  : page === "notifications" ? notificationsTitle(language)
                    : page === "support" ? t.support
                      : t.payments;
  const pageAccessAllowed = canAccessPage(page);
  const [unreadNotifications, refreshUnreadNotifications] = useUnreadNotifications(user ? token : "", page);
  const navigation = useMemo<NavigationItem[]>(() => {
    const notificationsItem: NavigationItem = { page: "notifications", label: notificationsTitle(language), href: appPagePath.notifications, badge: unreadNotifications };
    const supportItem: NavigationItem = { page: "support", label: t.support, href: appPagePath.support };
    const base: NavigationItem[] = [
      { page: "dashboard", label: t.dashboard, href: appPagePath.dashboard },
      { page: "classes", label: t.classes, href: appPagePath.classes },
    ];
    if (user?.role === "member") {
      return [
        ...base,
        notificationsItem,
        supportItem,
        { page: "bookings", label: t.myBookings, href: appPagePath.bookings },
        { page: "payments", label: t.payments, href: appPagePath.payments },
      ];
    }
    if (user?.role === "staff") {
      return [
        ...base,
        notificationsItem,
        supportItem,
        { page: "manageClasses", label: t.classEditor, href: appPagePath.manageClasses },
        { page: "trainers", label: t.trainers, href: appPagePath.trainers },
      ];
    }
    if (user?.role === "admin") {
      return [
        ...base,
        notificationsItem,
        supportItem,
        { page: "users", label: t.users, href: appPagePath.users },
        { page: "manageClasses", label: t.classEditor, href: appPagePath.manageClasses },
        { page: "adminBookings", label: t.allBookings, href: appPagePath.adminBookings },
        { page: "adminPayments", label: t.payments, href: appPagePath.adminPayments },
        { page: "trainers", label: t.trainers, href: appPagePath.trainers },
      ];
    }
    return base;
  }, [t.allBookings, t.classEditor, t.classes, t.dashboard, t.myBookings, t.payments, t.support, t.trainers, t.users, user?.role, language, unreadNotifications]);

  function canAccessPage(targetPage: AppPage): boolean {
    if (targetPage === "dashboard" || targetPage === "classes") return true;
    if (!user) return false;
    if (targetPage === "profile" || targetPage === "bookings" || targetPage === "payments" || targetPage === "notifications" || targetPage === "support") return true;
    if (targetPage === "trainers" || targetPage === "manageClasses") return isManager;
    return isAdmin;
  }

  function navigateToPage(nextPage: AppPage, scrollTarget?: string, replace = false) {
    setSelectedClass(null);
    const nextPath = appPagePath[nextPage];
    if (window.location.pathname !== nextPath || window.location.hash) {
      if (replace) window.history.replaceState({}, "", nextPath);
      else window.history.pushState({}, "", nextPath);
    }
    setPage(nextPage);
    if (scrollTarget) {
      window.requestAnimationFrame(() =>
        document.getElementById(scrollTarget)?.scrollIntoView({ behavior: "smooth", block: "start" }),
      );
    } else {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  function handlePageLink(event: MouseEvent<HTMLAnchorElement>, nextPage: AppPage) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!canAccessPage(nextPage) && !user) {
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("dashboard", "account-card");
      return;
    }
    if (!canAccessPage(nextPage)) {
      setError(t.errorNoPermission);
      navigateToPage("dashboard");
      return;
    }
    navigateToPage(nextPage);
  }

  const bookedClassIds = useMemo(
    () => new Set(bookings.map((booking) => booking.gym_class.id)),
    [bookings],
  );
  const upcomingBookings = useMemo(
    () =>
      bookings
        .filter(
          (booking) =>
            booking.status === "booked" &&
            new Date(booking.gym_class.starts_at).getTime() >= Date.now(),
        )
        .sort(
          (first, second) =>
            new Date(first.gym_class.starts_at).getTime() -
            new Date(second.gym_class.starts_at).getTime(),
        ),
    [bookings],
  );
  const visibleClasses = useMemo(() => {
    const selectedTrainer = trainers.find((trainer) => String(trainer.id) === classTrainerFilter);
    const selectedTrainerName = selectedTrainer?.full_name.trim().toLocaleLowerCase();
    const selectedType = classTypeFilter.trim().toLocaleLowerCase();

    return classes
      .filter((gymClass) => {
        if (classDateFilter && localDateKey(gymClass.starts_at) !== classDateFilter) return false;
        if (classTrainerFilter) {
          if (!selectedTrainer) return false;
          if (gymClass.trainer_id != null && String(gymClass.trainer_id) !== classTrainerFilter) return false;
          if (gymClass.trainer_id == null && gymClass.trainer.trim().toLocaleLowerCase() !== selectedTrainerName) return false;
        }
        if (selectedType && gymClass.class_type?.trim().toLocaleLowerCase() !== selectedType) return false;
        return true;
      })
      .sort((first, second) => (Date.parse(first.starts_at) - Date.parse(second.starts_at)) * (classSortOrder === "asc" ? 1 : -1));
  }, [classDateFilter, classSortOrder, classTrainerFilter, classTypeFilter, classes, trainers]);

  const classTypes = useMemo(() =>
    Array.from(new Set(classes.map((item) => item.class_type?.trim()).filter((value): value is string => Boolean(value))))
      .sort((first, second) => first.localeCompare(second)),
  [classes]);

  const loadClasses = useCallback(async (phrase: string) => {
    try {
      setClasses(await api.classes(phrase));
      setClassesLoadError("");
    } catch (reason) {
      const message = errorMessage(reason, languageRef.current);
      setError(message);
      setClassesLoadError(message);
    }
  }, []);

  async function openClassDetails(gymClass: GymClass) {
    setSelectedClass(gymClass);
    setClassDetailsError("");
    setClassDetailsLoading(true);
    try {
      setSelectedClass(await api.classDetails(gymClass.id));
    } catch (reason) {
      setClassDetailsError(errorMessage(reason, language));
    } finally {
      setClassDetailsLoading(false);
    }
  }

  const loadTrainers = useCallback(async () => {
    setTrainersLoading(true);
    try {
      setTrainers(await api.trainers());
      setTrainerError("");
    } catch (reason) {
      setTrainerError(errorMessage(reason, languageRef.current));
    } finally {
      setTrainersLoading(false);
    }
  }, []);

  const loadBookings = useCallback(async (activeToken: string) => {
    setBookingsLoading(true);
    setPaymentHistoryLoading(true);
    try {
      let historyError = "";
      // Bookings and their payment state are loaded together, so after every
      // book / cancel / pay the "My Bookings" page shows the real status.
      const [items, paymentItems, historyItems] = await Promise.all([
        api.bookings(activeToken),
        api.myPayments(activeToken).catch(() => [] as MyBookingPayment[]),
        api.paymentHistory(activeToken).catch((reason) => {
          historyError = errorMessage(reason, languageRef.current);
          return [] as PaymentHistoryItem[];
        }),
      ]);
      setBookings(items);
      setPayments(paymentItems);
      setPaymentHistory(historyItems);
      setPaymentHistoryError(historyError);
    } catch (reason) {
      setError(errorMessage(reason, languageRef.current));
    } finally {
      setBookingsLoading(false);
      setPaymentHistoryLoading(false);
    }
  }, []);

  const loadPeople = useCallback(async (activeToken: string, phrase: string) => {
    try {
      setUsers(await api.users(activeToken, phrase));
    } catch (reason) {
      setError(errorMessage(reason, languageRef.current));
    }
  }, []);

  const refresh = useCallback(async () => {
    await loadClasses(search);
    if (token) await loadBookings(token);
  }, [loadBookings, loadClasses, search, token]);

  useEffect(() => {
    const previousLanguage = previousLanguageRef.current;
    if (previousLanguage === language) return;
    setError((current) => localizeStoredMessage(current, previousLanguage, language));
    setAuthError((current) => localizeStoredMessage(current, previousLanguage, language));
    setNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setDashboardError((current) => localizeStoredMessage(current, previousLanguage, language));
    setDashboardNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setPaymentNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setProfileError((current) => localizeStoredMessage(current, previousLanguage, language));
    setProfileNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setSecurityError((current) => localizeStoredMessage(current, previousLanguage, language));
    setSecurityNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerError((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    previousLanguageRef.current = language;
  }, [language]);

  useEffect(() => {
    localStorage.setItem(LANGUAGE_KEY, language);
    document.documentElement.lang = language === "kk" ? "kk-KZ" : language;
    document.title = page === "dashboard" ? t.dashboardPageTitle
      : page === "classes" ? t.classesPageTitle
        : page === "bookings" ? t.bookingsPageTitle
          : page === "profile" ? t.accountPageTitle
            : page === "trainers" ? t.trainersPageTitle
              : page === "manageClasses" ? t.manageClassesPageTitle
                : page === "users" ? t.usersPageTitle
                  : page === "adminBookings" ? t.adminBookingsPageTitle
                    : page === "support" ? t.supportPageTitle
                      : t.paymentsPageTitle;
    document
      .querySelector<HTMLMetaElement>('meta[name="description"]')
      ?.setAttribute("content", t.pageDescription);
  }, [language, page, t.accountPageTitle, t.adminBookingsPageTitle, t.bookingsPageTitle, t.classesPageTitle, t.dashboardPageTitle, t.manageClassesPageTitle, t.pageDescription, t.paymentsPageTitle, t.trainersPageTitle, t.usersPageTitle]);

  useEffect(() => {
    function syncPageFromLocation() {
      setPage(pageFromPath(window.location.pathname, window.location.hash));
    }
    window.addEventListener("popstate", syncPageFromLocation);
    return () => window.removeEventListener("popstate", syncPageFromLocation);
  }, []);

  useEffect(() => {
    const legacyHashTargets: Record<string, { page: AppPage; elementId: string }> = {
      "#account-card": { page: "dashboard", elementId: "account-card" },
      "#schedule": { page: "classes", elementId: "schedule" },
      "#studio-tools": { page: "manageClasses", elementId: "studio-tools" },
    };
    const target = legacyHashTargets[window.location.hash];
    if (!target || target.page !== page) return;
    window.requestAnimationFrame(() =>
      document.getElementById(target.elementId)?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  }, [page, user]);

  useEffect(() => {
    if (loading || pageAccessAllowed) return;
    if (!user) {
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("dashboard", "account-card", true);
    } else {
      setError(t.errorNoPermission);
      navigateToPage("dashboard", undefined, true);
    }
  }, [loading, pageAccessAllowed, t.errorNoPermission, t.loginRequired, user]);

  useEffect(() => {
    let active = true;
    async function start() {
      setLoading(true);
      try {
        await loadClasses("");
        if (token) {
          const profile = await api.me(token);
          if (!active) return;
          setUser(profile);
          setProfileDraft({ name: profile.name, email: profile.email });
          await loadBookings(token);
        }
      } catch {
        localStorage.removeItem(TOKEN_KEY);
        setToken("");
        setUser(null);
      } finally {
        if (active) setLoading(false);
      }
    }
    void start();
    return () => {
      active = false;
    };
  }, [loadBookings, loadClasses, token]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadClasses(search), 180);
    return () => window.clearTimeout(timer);
  }, [loadClasses, search]);

  useEffect(() => {
    if (token && isAdmin) {
      void loadPeople(token, peopleSearch);
    } else {
      setUsers([]);
    }
  }, [isAdmin, loadPeople, peopleSearch, token]);

  useEffect(() => {
    void loadTrainers();
  }, [loadTrainers]);

  function storeSession(result: AuthResult) {
    localStorage.setItem(TOKEN_KEY, result.access_token);
    setToken(result.access_token);
    setUser(result.user);
    setProfileDraft({ name: result.user.name, email: result.user.email });
    setProfileEditing(false);
    setProfileError("");
    setProfileNotice("");
    setAuthPassword("");
    setNotice(t.welcome + ", " + result.user.name.split(" ")[0] + ".");
    setError("");
    setAuthError("");
    setDashboardError("");
    setDashboardNotice("");
    setPaymentNotice("");
    void loadBookings(result.access_token);
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setAuthError("");
    setNotice("");
    try {
      const result =
        authMode === "login"
          ? await api.login(authEmail, authPassword)
          : await api.register(authName, authEmail, authPassword);
      storeSession(result);
    } catch (reason) {
      setAuthError(errorMessage(reason, language));
    } finally {
      setBusy(false);
    }
  }

  async function signOut(messageAfterSignOut = "") {
    const currentToken = token;
    setBusy(true);
    try {
      if (currentToken) await api.logout(currentToken);
    } catch {
      // Local sign-out still clears the browser session if the network is down.
    } finally {
      localStorage.removeItem(TOKEN_KEY);
      setToken("");
      setUser(null);
      setBookings([]);
      setPayments([]);
      setProfileDraft({ name: "", email: "" });
      setProfileEditing(false);
      setProfileError("");
      setProfileNotice("");
      setSecurityError("");
      setSecurityNotice("");
      setBusy(false);
      setNotice("");
      setDashboardError("");
      setDashboardNotice("");
      setPaymentNotice("");
      setAuthMode("login");
      setAuthError(messageAfterSignOut);
      navigateToPage("dashboard");
    }
  }

  function beginProfileEdit() {
    if (!user) return;
    setProfileDraft({ name: user.name, email: user.email });
    setProfileError("");
    setProfileNotice("");
    setProfileEditing(true);
  }

  function cancelProfileEdit() {
    if (user) setProfileDraft({ name: user.name, email: user.email });
    setProfileError("");
    setProfileEditing(false);
  }

  async function submitProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setProfileBusy(true);
    setProfileError("");
    setProfileNotice("");
    try {
      const updated = await api.updateProfile(token, profileDraft);
      setUser(updated);
      setProfileDraft({ name: updated.name, email: updated.email });
      setProfileEditing(false);
      setProfileNotice(t.profileSaved);
    } catch (reason) {
      setProfileError(errorMessage(reason, language));
    } finally {
      setProfileBusy(false);
    }
  }

  async function submitPasswordChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setSecurityError("");
    setSecurityNotice("");
    if (passwordDraft.next !== passwordDraft.confirm) {
      setSecurityError(t.passwordMismatch);
      return;
    }
    setSecurityBusy(true);
    try {
      await api.changePassword(token, passwordDraft.current, passwordDraft.next);
      setPasswordDraft({ current: "", next: "", confirm: "" });
      await signOut(t.passwordChangedPleaseLogin);
    } catch (reason) {
      setSecurityError(errorMessage(reason, language));
    } finally {
      setSecurityBusy(false);
    }
  }

  async function submitAccountDeactivation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !window.confirm(t.deactivateConfirm)) return;
    setSecurityError("");
    setSecurityNotice("");
    setSecurityBusy(true);
    try {
      await api.deactivateAccount(token, deactivationPassword);
      setDeactivationPassword("");
      await signOut(t.accountDeactivated);
    } catch (reason) {
      setSecurityError(errorMessage(reason, language));
    } finally {
      setSecurityBusy(false);
    }
  }

  async function toggleBooking(
    gymClass: GymClass,
    feedbackArea: "schedule" | "dashboard" = "schedule",
  ): Promise<boolean> {
    const showError = feedbackArea === "dashboard" ? setDashboardError : setError;
    const showNotice = feedbackArea === "dashboard" ? setDashboardNotice : setNotice;
    if (!token) {
      showError(t.signInToBook + ".");
      showNotice("");
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("dashboard", "account-card");
      return false;
    }
    const isCancellation = bookedClassIds.has(gymClass.id);
    setBusy(true);
    if (selectedClass?.id === gymClass.id) setClassDetailsError("");
    showError("");
    showNotice("");
    try {
      if (isCancellation) {
        await api.cancel(token, gymClass.id);
      } else {
        await api.book(token, gymClass.id);
      }
      showNotice(
        (isCancellation ? t.cancellationSuccess : t.bookingSuccess) +
          " " +
          gymClass.title +
          ".",
      );
      await refresh();
      if (selectedClass?.id === gymClass.id) {
        try {
          setSelectedClass(await api.classDetails(gymClass.id));
        } catch {
          // Keep the selected class snapshot if refreshing the details fails.
        }
      }
      return true;
    } catch (reason) {
      showNotice("");
      const message = errorMessage(reason, language);
      showError(message);
      if (selectedClass?.id === gymClass.id) setClassDetailsError(message);
      await loadClasses(search);
      await loadBookings(token);
      return false;
    } finally {
      setBusy(false);
    }
  }

  function editClass(gymClass: GymClass) {
    setEditingClassId(gymClass.id);
    setClassDraft({
      title: gymClass.title,
      description: gymClass.description,
      trainer: gymClass.trainer,
      trainer_id: gymClass.trainer_id ?? null,
      starts_at: localDateTime(gymClass.starts_at),
      duration_minutes: gymClass.duration_minutes,
      capacity: gymClass.capacity,
      location: gymClass.location,
      price: Number(gymClass.price ?? 3000),
    });
    setShowClassForm(true);
    navigateToPage("manageClasses");
  }

  function startNewClass() {
    setEditingClassId(null);
    setClassDraft(emptyClass);
    setShowClassForm(true);
  }

  async function saveClass(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !classDraft.starts_at) return;
    setBusy(true);
    setError("");
    try {
      const payload = {
        ...classDraft,
        starts_at: new Date(classDraft.starts_at).toISOString(),
      };
      if (editingClassId) await api.updateClass(token, editingClassId, payload);
      else await api.createClass(token, payload);
      setShowClassForm(false);
      setEditingClassId(null);
      setClassDraft(emptyClass);
      setNotice(t.classSaved);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason, language));
    } finally {
      setBusy(false);
    }
  }

  function startNewTrainer() {
    setEditingTrainerId(null);
    setTrainerDraft({ full_name: "", specialization: "", experience: 0, description: "", email: "", phone: "" });
    setTrainerError("");
    setTrainerNotice("");
    setShowTrainerForm(true);
  }

  function editTrainer(trainer: Trainer) {
    setEditingTrainerId(trainer.id);
    setTrainerDraft({
      full_name: trainer.full_name,
      specialization: trainer.specialization,
      experience: trainer.experience,
      description: trainer.description ?? "",
      email: trainer.email ?? "",
      phone: trainer.phone ?? "",
    });
    setTrainerError("");
    setTrainerNotice("");
    setShowTrainerForm(true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function saveTrainer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setTrainerBusy(true);
    setTrainerError("");
    setTrainerNotice("");
    const payload: TrainerDraft = {
      ...trainerDraft,
      full_name: trainerDraft.full_name.trim(),
      specialization: trainerDraft.specialization.trim(),
      description: trainerDraft.description.trim(),
      email: trainerDraft.email.trim().toLowerCase(),
      phone: trainerDraft.phone.trim(),
    };
    try {
      if (editingTrainerId !== null) {
        await api.updateTrainer(token, editingTrainerId, payload);
      } else {
        await api.createTrainer(token, payload);
      }
      setShowTrainerForm(false);
      setEditingTrainerId(null);
      setTrainerDraft({ full_name: "", specialization: "", experience: 0, description: "", email: "", phone: "" });
      setTrainerNotice(t.trainerSaved);
      await loadTrainers();
    } catch (reason) {
      setTrainerError(errorMessage(reason, language));
    } finally {
      setTrainerBusy(false);
    }
  }

  async function removeTrainer(trainer: Trainer) {
    if (!token || !window.confirm(t.confirmDeleteTrainer)) return;
    setTrainerBusy(true);
    setTrainerError("");
    setTrainerNotice("");
    try {
      await api.deleteTrainer(token, trainer.id);
      setTrainerNotice(t.trainerDeleted);
      await loadTrainers();
    } catch (reason) {
      setTrainerError(errorMessage(reason, language));
    } finally {
      setTrainerBusy(false);
    }
  }

  async function removeClass(classId: number) {
    if (!token || !window.confirm(t.confirmDeleteClass)) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteClass(token, classId);
      setNotice(t.classDeleted);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason, language));
    } finally {
      setBusy(false);
    }
  }

  async function createPerson(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setBusy(true);
    setError("");
    try {
      await api.createUser(token, personDraft);
      setPersonDraft({ name: "", email: "", password: "", role: "staff" });
      setNotice(t.accountCreated);
      await loadPeople(token, peopleSearch);
    } catch (reason) {
      setError(errorMessage(reason, language));
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(target: User, role: Role) {
    if (!token) return;
    setError("");
    try {
      const updated = await api.updateUserRole(token, target.id, role);
      setUsers((current) => current.map((person) => (person.id === target.id ? updated : person)));
    } catch (reason) {
      setError(errorMessage(reason, language));
    }
  }

  async function removePerson(target: User) {
    if (!token || !window.confirm(t.confirmDeletePerson)) return;
    setError("");
    try {
      await api.deleteUser(token, target.id);
      setUsers((current) => current.filter((person) => person.id !== target.id));
      await loadClasses(search);
    } catch (reason) {
      setError(errorMessage(reason, language));
    }
  }

  function updateClassDraft(field: Exclude<keyof ClassDraft, "trainer_id">, value: string) {
    setClassDraft((current) => ({
      ...current,
      [field]:
        field === "capacity" || field === "duration_minutes" || field === "price"
          ? Number(value)
          : value,
    }));
  }

  function selectClassTrainer(value: string) {
    if (value === "legacy") {
      setClassDraft((current) => ({ ...current, trainer_id: null }));
      return;
    }
    const trainerId = Number(value);
    const selectedTrainer = trainers.find((trainer) => trainer.id === trainerId);
    if (!selectedTrainer) {
      setClassDraft((current) => ({ ...current, trainer: "", trainer_id: null }));
      return;
    }
    setClassDraft((current) => ({
      ...current,
      trainer: selectedTrainer.full_name,
      trainer_id: selectedTrainer.id,
    }));
  }

  return (
    <AppLayout
      page={page}
      pageTitle={pageTitle}
      navigation={navigation}
      user={user}
      language={language}
      t={t}
      busy={busy}
      onNavigate={handlePageLink}
      onLanguageChange={setLanguage}
      onLogout={() => void signOut()}
      onLogin={() => {
        setAuthMode("login");
        setAuthError("");
        navigateToPage("dashboard", "account-card");
      }}
      onRegister={() => {
        setAuthMode("register");
        setAuthError("");
        navigateToPage("dashboard", "account-card");
      }}
      onAccount={() => navigateToPage("profile")}
    >
        {page === "dashboard" && (
          <DashboardPage
            user={user}
            token={token}
            bookings={bookings}
            upcomingBookings={upcomingBookings}
            bookingsLoading={bookingsLoading}
            upcomingCount={upcomingBookings.length}
            classes={classes}
            classesLoading={loading}
            classesError={classesLoadError}
            trainers={trainers}
            trainersLoading={trainersLoading}
            trainersError={trainerError}
            language={language}
            t={t}
            busy={busy}
            authMode={authMode}
            authName={authName}
            authEmail={authEmail}
            authPassword={authPassword}
            authError={authError}
            onAuthModeChange={setAuthMode}
            onAuthNameChange={setAuthName}
            onAuthEmailChange={setAuthEmail}
            onAuthPasswordChange={setAuthPassword}
            onAuthErrorClear={() => setAuthError("")}
            onSubmitAuth={(event) => void submitAuth(event)}
            onAuthAction={(mode) => {
              setAuthMode(mode);
              setAuthError("");
              navigateToPage("dashboard", "account-card");
            }}
            onNavigate={(targetPage) => navigateToPage(targetPage)}
          />
        )}

        {page === "classes" && (
          <ClassesPage
            classes={visibleClasses}
            language={language}
            t={t}
            search={search}
            trainers={trainers}
            trainersLoading={trainersLoading}
            dateFilter={classDateFilter}
            trainerFilter={classTrainerFilter}
            classTypes={classTypes}
            typeFilter={classTypeFilter}
            sortOrder={classSortOrder}
            loading={loading}
            busy={busy}
            loggedIn={Boolean(user)}
            manager={false}
            managementMode={false}
            bookedClassIds={bookedClassIds}
            error={error}
            notice={notice}
            onSearchChange={setSearch}
            onDateFilterChange={setClassDateFilter}
            onTrainerFilterChange={setClassTrainerFilter}
            onTypeFilterChange={setClassTypeFilter}
            onSortChange={setClassSortOrder}
            onClearFilters={() => {
              setSearch("");
              setClassDateFilter("");
              setClassTrainerFilter("");
              setClassTypeFilter("");
              setClassSortOrder("asc");
            }}
            onClearError={() => setError("")}
            onClearNotice={() => setNotice("")}
            onBook={(gymClass) => void toggleBooking(gymClass)}
            onViewDetails={(gymClass) => void openClassDetails(gymClass)}
            onEdit={editClass}
            onDelete={(classId) => void removeClass(classId)}
          />
        )}

        {page === "bookings" && user && (
          <MemberBookingsPage
            bookings={upcomingBookings}
            totalCount={bookings.length}
            loading={bookingsLoading}
            busy={busy}
            language={language}
            t={t}
            error={dashboardError}
            notice={dashboardNotice}
            onClearError={() => setDashboardError("")}
            onClearNotice={() => setDashboardNotice("")}
            onBrowseClasses={() => navigateToPage("classes")}
            onCancel={(booking) => void toggleBooking(booking.gym_class, "dashboard")}
          />
        )}

        <NotificationToast token={user ? token : ""} userId={user?.id ?? 0} language={language} page={page} unread={unreadNotifications} onOpen={() => navigateToPage("notifications")} />

        {page === "notifications" && user && token && (
          <NotificationsPanel token={token} language={language} onChange={refreshUnreadNotifications} />
        )}

        {page === "payments" && user && (
          <MemberPaymentsPage
            payments={payments}
            history={paymentHistory}
            historyLoading={paymentHistoryLoading}
            historyError={paymentHistoryError}
            token={token}
            language={language}
            t={t}
            loading={bookingsLoading}
            busy={busy}
            notice={paymentNotice}
            onPaid={(message) => {
              setPaymentNotice(message);
              void loadBookings(token);
            }}
          />
        )}

        {page === "support" && user && token && (
          <FeedbackPage token={token} language={language} t={t} />
        )}

        {page === "profile" && user && (
          <section className="profile-page" aria-labelledby="profile-title">
            <div className="profile-page-heading">
              <div className="section-kicker"><span>03</span> / {t.myAccount}</div>
              <h1 id="profile-title">{t.myAccount}<span className="heading-period">.</span></h1>
              <p>{t.profileIntro}</p>
            </div>
            <div className="profile-page-card">
              <div className="profile-account-actions">
                <button className="outline-button profile-signout" type="button" onClick={() => void signOut()} disabled={busy}>
                  {t.logout}<span aria-hidden="true">↗</span>
                </button>
              </div>
              <div className="profile-identity">
                <div className="profile-avatar profile-avatar-large">{user.name.slice(0, 1).toUpperCase()}</div>
                <div className="profile-name-block">
                  <span>{t.fullName}</span>
                  <strong>{user.name}</strong>
                </div>
                <span className={"role-tag role-" + user.role}>{roleLabel(user.role, t)}</span>
              </div>
              {profileEditing ? (
                <form className="profile-edit-form" onSubmit={submitProfile} aria-label={t.editProfile}>
                  <label htmlFor="profile-name">{t.fullName}
                    <input
                      id="profile-name"
                      type="text"
                      autoComplete="name"
                      minLength={2}
                      maxLength={100}
                      required
                      value={profileDraft.name}
                      onChange={(event) => setProfileDraft((current) => ({ ...current, name: event.target.value }))}
                      disabled={profileBusy}
                    />
                  </label>
                  <label htmlFor="profile-email">{t.email}
                    <input
                      id="profile-email"
                      type="email"
                      autoComplete="email"
                      maxLength={150}
                      required
                      value={profileDraft.email}
                      onChange={(event) => setProfileDraft((current) => ({ ...current, email: event.target.value }))}
                      disabled={profileBusy}
                    />
                  </label>
                  <div className="profile-role-field">
                    <span>{t.accountRole}</span>
                    <strong>{roleLabel(user.role, t)}</strong>
                  </div>
                  <div className="profile-form-actions">
                    <button className="submit-button" type="submit" disabled={profileBusy}>
                      {profileBusy ? t.saving : t.saveProfile}<span aria-hidden="true">↗</span>
                    </button>
                    <button className="outline-button" type="button" onClick={cancelProfileEdit} disabled={profileBusy}>
                      {t.discard}
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <dl className="profile-details">
                    <div>
                      <dt>{t.email}</dt>
                      <dd>{user.email || t.notAvailable}</dd>
                    </div>
                    {user.username && <div><dt>{t.username}</dt><dd>{user.username}</dd></div>}
                    <div>
                      <dt>{t.accountRole}</dt>
                      <dd>{roleLabel(user.role, t)}</dd>
                    </div>
                  </dl>
                  {user.username && user.role !== "member" ? (
                    <p className="profile-edit-unavailable" role="note">{t.profileEditUnavailable}</p>
                  ) : (
                    <button className="outline-button profile-edit-button" type="button" onClick={beginProfileEdit}>
                      {t.editProfile}<span aria-hidden="true">↗</span>
                    </button>
                  )}
                </>
              )}
              {profileError && <div className="message message-error profile-message" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{profileError}<button type="button" onClick={() => setProfileError("")} aria-label={t.dismissMessage}>×</button></div>}
              {profileNotice && <div className="message message-success profile-message" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{profileNotice}<button type="button" onClick={() => setProfileNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            </div>
            <div className="profile-page-card account-security-card">
              <h2>{t.securityTitle}</h2>
              <p>{t.securityIntro}</p>
              {securityError && <div className="message message-error" role="alert" aria-live="assertive">{securityError}</div>}
              {securityNotice && <div className="message message-success" role="status" aria-live="polite">{securityNotice}</div>}
              <form className="profile-edit-form" onSubmit={(event) => void submitPasswordChange(event)}>
                <label>{t.currentPassword}
                  <input type="password" autoComplete="current-password" required maxLength={128} value={passwordDraft.current} onChange={(event) => setPasswordDraft((current) => ({ ...current, current: event.target.value }))} disabled={securityBusy} />
                </label>
                <label>{t.newPassword}
                  <input type="password" autoComplete="new-password" required minLength={10} maxLength={128} value={passwordDraft.next} onChange={(event) => setPasswordDraft((current) => ({ ...current, next: event.target.value }))} disabled={securityBusy} />
                </label>
                <label>{t.confirmNewPassword}
                  <input type="password" autoComplete="new-password" required minLength={10} maxLength={128} value={passwordDraft.confirm} onChange={(event) => setPasswordDraft((current) => ({ ...current, confirm: event.target.value }))} disabled={securityBusy} />
                </label>
                <button className="submit-button" type="submit" disabled={securityBusy}>{securityBusy ? t.saving : t.changePassword}<span aria-hidden="true">↗</span></button>
              </form>
              <form className="deactivate-account-form" onSubmit={(event) => void submitAccountDeactivation(event)}>
                <strong>{t.deactivateAccount}</strong>
                <p>{t.deactivateWarning}</p>
                <label>{t.currentPassword}
                  <input type="password" autoComplete="current-password" required maxLength={128} value={deactivationPassword} onChange={(event) => setDeactivationPassword(event.target.value)} disabled={securityBusy} />
                </label>
                <button className="outline-button danger-outline-button" type="submit" disabled={securityBusy}>{t.deactivateAccount}</button>
              </form>
            </div>
          </section>
        )}

        {(page === "bookings" || page === "profile" || page === "trainers" || page === "manageClasses" || page === "users" || page === "adminBookings" || page === "payments" || page === "adminPayments" || page === "support") && !user && loading && (
          <div className="protected-page-loading" role="status" aria-live="polite">{t.loading}</div>
        )}

        {page === "trainers" && user && isManager && (
          <section className="trainer-management-page" aria-labelledby="trainer-page-title">
            <div className="trainer-page-heading">
              <div className="section-kicker"><span>04</span> / {t.manage}</div>
              <h1 id="trainer-page-title">{t.manageTrainers}<span className="heading-period">.</span></h1>
              <p>{t.trainersIntro}</p>
            </div>
            <div className="trainer-page-toolbar">
              <span>{trainers.length} {t.trainers.toLowerCase()}</span>
              {!showTrainerForm && (
                <button className="outline-button" type="button" onClick={startNewTrainer} disabled={trainerBusy}>
                  + {t.addTrainer}
                </button>
              )}
            </div>
            {trainerError && <div className="message message-error trainer-message" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{trainerError}<button type="button" onClick={() => setTrainerError("")} aria-label={t.dismissMessage}>×</button></div>}
            {trainerNotice && <div className="message message-success trainer-message" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{trainerNotice}<button type="button" onClick={() => setTrainerNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            {showTrainerForm && (
              <form className="editor-form trainer-editor" onSubmit={(event) => void saveTrainer(event)} aria-label={editingTrainerId === null ? t.addTrainer : t.editTrainer}>
                <div className="editor-title-row">
                  <h2>{editingTrainerId === null ? t.addTrainer : t.editTrainer}</h2>
                  <button
                    type="button"
                    className="close-button"
                    aria-label={t.close}
                    onClick={() => { setShowTrainerForm(false); setEditingTrainerId(null); }}
                    disabled={trainerBusy}
                  >×</button>
                </div>
                <div className="editor-grid">
                  <label>{t.fullName}<input required minLength={2} maxLength={100} autoComplete="name" value={trainerDraft.full_name} onChange={(event) => setTrainerDraft((current) => ({ ...current, full_name: event.target.value }))} disabled={trainerBusy} /></label>
                  <label>{t.trainerEmail}<input required type="email" maxLength={100} autoComplete="email" value={trainerDraft.email} onChange={(event) => setTrainerDraft((current) => ({ ...current, email: event.target.value }))} disabled={trainerBusy} /></label>
                  <label>{t.specialization}<input required minLength={2} maxLength={100} value={trainerDraft.specialization} onChange={(event) => setTrainerDraft((current) => ({ ...current, specialization: event.target.value }))} disabled={trainerBusy} /></label>
                  <label>{t.trainerPhone}<input type="tel" maxLength={20} autoComplete="tel" value={trainerDraft.phone} onChange={(event) => setTrainerDraft((current) => ({ ...current, phone: event.target.value }))} disabled={trainerBusy} /></label>
                  <label>{t.experienceYears}<input required type="number" min={0} max={50} step={1} value={trainerDraft.experience} onChange={(event) => setTrainerDraft((current) => ({ ...current, experience: Number(event.target.value) }))} disabled={trainerBusy} /></label>
                  <label className="span-two">{t.trainerDescription}<textarea rows={3} value={trainerDraft.description} onChange={(event) => setTrainerDraft((current) => ({ ...current, description: event.target.value }))} disabled={trainerBusy} /></label>
                </div>
                <div className="editor-actions">
                  <button className="submit-button compact" type="submit" disabled={trainerBusy}>{trainerBusy ? t.saving : t.saveClass}<span aria-hidden="true">↗</span></button>
                  <button type="button" className="text-button" onClick={() => { setShowTrainerForm(false); setEditingTrainerId(null); }} disabled={trainerBusy}>{t.discard}</button>
                </div>
              </form>
            )}
            {trainersLoading ? (
              <div className="trainer-empty" role="status" aria-live="polite">{t.trainerLoading}</div>
            ) : trainers.length === 0 ? (
              <div className="trainer-empty">
                <strong>{t.trainerEmpty}</strong>
                <span>{t.trainerEmptyHint}</span>
                {!showTrainerForm && <button className="outline-button" type="button" onClick={startNewTrainer}>+ {t.addTrainer}</button>}
              </div>
            ) : (
              <div className="trainer-list">
                {trainers.map((trainer) => (
                  <article className="trainer-row" key={trainer.id}>
                    <div className="trainer-initial" aria-hidden="true">{trainer.full_name.slice(0, 1).toUpperCase()}</div>
                    <div className="trainer-main">
                      <h2>{trainer.full_name}</h2>
                      <span>{trainer.specialization} · {trainer.experience} {t.experienceYears.toLowerCase()}</span>
                      <p>{trainer.description?.trim() || t.noTrainerDescription}</p>
                    </div>
                    <div className="trainer-actions">
                      <button type="button" className="trainer-edit-action" onClick={() => editTrainer(trainer)} disabled={trainerBusy}>{t.editTrainer}</button>
                      <button type="button" className="trainer-delete-action" onClick={() => void removeTrainer(trainer)} disabled={trainerBusy} aria-label={t.delete + ": " + trainer.full_name}>{t.delete}</button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}

        {page === "manageClasses" && user && isManager && (
          <>
          <section className="management-section" id="studio-tools">
            <div className="management-heading">
              <div>
                <div className="section-kicker"><span>{user ? "03" : "02"}</span> / {t.manage}</div>
                <h2>{t.classEditor}<span className="heading-period">.</span></h2>
              </div>
              {!showClassForm && <button className="outline-button" onClick={startNewClass}>+ {t.newClass}</button>}
            </div>
            {error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{error}<button type="button" onClick={() => setError("")} aria-label={t.dismissMessage}>×</button></div>}
            {notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{notice}<button type="button" onClick={() => setNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            <p className="management-copy">{t.roleHelp}</p>
            {showClassForm && (
              <form className="editor-form" onSubmit={(event) => void saveClass(event)}>
                <div className="editor-title-row">
                  <h3>{editingClassId ? t.editClass : t.newClass}</h3>
                  <button type="button" className="close-button" aria-label={t.close} onClick={() => { setShowClassForm(false); setEditingClassId(null); }}>×</button>
                </div>
                <div className="editor-grid">
                  <label>{t.className}<input required minLength={2} maxLength={100} value={classDraft.title} onChange={(event) => updateClassDraft("title", event.target.value)} /></label>
                  <label>{t.trainer}
                    <select
                      required
                      value={classDraft.trainer_id != null ? String(classDraft.trainer_id) : classDraft.trainer ? "legacy" : ""}
                      onChange={(event) => selectClassTrainer(event.target.value)}
                      aria-label={t.trainer}
                    >
                      <option value="" disabled>{trainersLoading ? t.trainerLoading : t.selectTrainer}</option>
                      {classDraft.trainer && <option value="legacy">{t.legacyTrainerOption}: {classDraft.trainer}</option>}
                      {classDraft.trainer_id != null && !trainers.some((trainer) => trainer.id === classDraft.trainer_id) && (
                        <option value={String(classDraft.trainer_id)}>{classDraft.trainer}</option>
                      )}
                      {trainers.map((trainer) => <option value={String(trainer.id)} key={trainer.id}>{trainer.full_name}</option>)}
                    </select>
                    {trainers.length === 0 && !trainersLoading && classDraft.trainer_id == null && (
                      <span className="trainer-select-help">{t.noTrainersAvailable} <a href={appPagePath.trainers} onClick={(event) => handlePageLink(event, "trainers")}>{t.manageTrainers}</a></span>
                    )}
                  </label>
                  <label className="span-two">{t.description}<textarea maxLength={1000} rows={2} value={classDraft.description} onChange={(event) => updateClassDraft("description", event.target.value)} /></label>
                  <label>{t.startTime}<input required type="datetime-local" value={classDraft.starts_at} onChange={(event) => updateClassDraft("starts_at", event.target.value)} /></label>
                  <label>{t.room}<input maxLength={120} value={classDraft.location} onChange={(event) => updateClassDraft("location", event.target.value)} /></label>
                  <label>{t.duration}<input required type="number" min={15} max={300} value={classDraft.duration_minutes} onChange={(event) => updateClassDraft("duration_minutes", event.target.value)} /></label>
                  <label>{t.capacity}<input required type="number" min={1} max={30} value={classDraft.capacity} onChange={(event) => updateClassDraft("capacity", event.target.value)} /></label>
                  <label>{t.price}<input required type="number" min={0} step="0.01" value={classDraft.price} onChange={(event) => updateClassDraft("price", event.target.value)} /></label>
                </div>
                <div className="editor-actions">
                  <button className="submit-button compact" type="submit" disabled={busy}>{editingClassId ? t.saveClass : t.addClass}<span>↗</span></button>
                  <button type="button" className="text-button" onClick={() => { setShowClassForm(false); setEditingClassId(null); }}>{t.discard}</button>
                </div>
              </form>
            )}
          </section>
          <ClassesPage
            classes={visibleClasses}
            language={language}
            t={t}
            search={search}
            trainers={trainers}
            trainersLoading={trainersLoading}
            dateFilter={classDateFilter}
            trainerFilter={classTrainerFilter}
            classTypes={classTypes}
            typeFilter={classTypeFilter}
            sortOrder={classSortOrder}
            loading={loading}
            busy={busy}
            loggedIn={Boolean(user)}
            manager={true}
            managementMode={true}
            bookedClassIds={bookedClassIds}
            error=""
            notice=""
            onSearchChange={setSearch}
            onDateFilterChange={setClassDateFilter}
            onTrainerFilterChange={setClassTrainerFilter}
            onTypeFilterChange={setClassTypeFilter}
            onSortChange={setClassSortOrder}
            onClearFilters={() => {
              setSearch("");
              setClassDateFilter("");
              setClassTrainerFilter("");
              setClassTypeFilter("");
              setClassSortOrder("asc");
            }}
            onClearError={() => setError("")}
            onClearNotice={() => setNotice("")}
            onBook={(gymClass) => void toggleBooking(gymClass)}
            onViewDetails={(gymClass) => void openClassDetails(gymClass)}
            onEdit={editClass}
            onDelete={(classId) => void removeClass(classId)}
          />
          </>
        )}

        {page === "adminBookings" && isAdmin && token && <AdminOverview token={token} language={language} view="bookings" />}
        {page === "adminPayments" && isAdmin && token && <AdminPayments token={token} language={language} />}

        {page === "users" && isAdmin && (
          <section className="management-section people-section">
            <div className="management-heading">
              <div>
                <div className="section-kicker"><span>{user ? "04" : "03"}</span> / {t.roleAdmin}</div>
                <h2>{t.users}<span className="heading-period">.</span></h2>
              </div>
            </div>
            {error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{error}<button type="button" onClick={() => setError("")} aria-label={t.dismissMessage}>×</button></div>}
            {notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{notice}<button type="button" onClick={() => setNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            <form className="person-create-form" onSubmit={(event) => void createPerson(event)}>
              <div className="person-form-title"><span className="small-plus">+</span><strong>{t.addPerson}</strong></div>
              <div className="person-create-grid">
                <label>{t.fullName}<input required minLength={2} maxLength={100} value={personDraft.name} onChange={(event) => setPersonDraft({ ...personDraft, name: event.target.value })} /></label>
                <label>{t.email}<input required type="email" maxLength={150} value={personDraft.email} onChange={(event) => setPersonDraft({ ...personDraft, email: event.target.value })} /></label>
                <label>{t.tempPassword}<input required type="password" minLength={10} maxLength={128} value={personDraft.password} onChange={(event) => setPersonDraft({ ...personDraft, password: event.target.value })} /></label>
                <label>{t.roleAdmin}
                  <select value={personDraft.role} onChange={(event) => setPersonDraft({ ...personDraft, role: event.target.value as Role })}>
                    <option value="member">{t.roleMember}</option>
                    <option value="staff">{t.roleStaff}</option>
                    <option value="admin">{t.roleAdmin}</option>
                  </select>
                </label>
              </div>
              <button className="outline-button" type="submit" disabled={busy}>{t.createPerson}<span>↗</span></button>
            </form>
            <label className="people-search"><span>⌕</span><input value={peopleSearch} onChange={(event) => setPeopleSearch(event.target.value)} placeholder={t.searchMembers} /></label>
            {users.length === 0 ? <div className="people-empty">{t.noMembers}</div> : (
              <div className="people-list">
                {users.map((person) => (
                  <div className="person-row" key={person.id}>
                    <div className="person-initial">{person.name.slice(0, 1).toUpperCase()}</div>
                    <div className="person-main"><strong>{person.name}</strong><span>{person.email || person.username || t.notAvailable}</span></div>
                    <select aria-label={t.members + ": " + person.name} value={person.role} onChange={(event) => void changeRole(person, event.target.value as Role)}>
                      <option value="member">{t.roleMember}</option>
                      <option value="staff">{t.roleStaff}</option>
                      <option value="admin">{t.roleAdmin}</option>
                    </select>
                    <button className="delete-person" title={t.deletePerson} aria-label={t.deletePerson + ": " + person.name} onClick={() => void removePerson(person)}>×</button>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
        {selectedClass && <ClassDetailsModal
          gymClass={selectedClass}
          language={language}
          t={t}
          user={user}
          booked={bookedClassIds.has(selectedClass.id)}
          busy={busy}
          loading={classDetailsLoading}
          error={classDetailsError}
          onClose={() => setSelectedClass(null)}
          onBook={(gymClass) => {
            void toggleBooking(gymClass).then((success) => {
              if (success) setSelectedClass(null);
            });
          }}
        />}
    </AppLayout>
  );
}

type TranslationKey = keyof typeof messages.en;

const apiErrorTranslations: Record<string, TranslationKey> = {
  "Something went wrong. Please try again.": "errorGeneric",
  "An account with this email already exists.": "errorAccountExists",
  "Email or password is incorrect.": "errorInvalidCredentials",
  "Sign in to continue.": "errorSignInToContinue",
  "Your session has expired. Please sign in again.": "errorSessionExpired",
  "Please sign in again.": "errorSignInAgain",
  "Your session has ended. Please sign in again.": "errorSessionExpired",
  "This account is deactivated.": "accountDeactivated",
  "Current password is incorrect.": "incorrectCurrentPassword",
  "Choose a password different from the current one.": "passwordSame",
  "This feature is unavailable until its approved additive database migration is applied.": "featureMigrationRequired",
  "Your account does not have permission for this action.": "errorNoPermission",
  "This trainer is assigned to one or more classes. Reassign them before deleting.": "errorTrainerAssigned",
  "A trainer with this name already exists.": "errorTrainerDuplicate",
  "This trainer could not be found.": "errorTrainerNotFound",
  "Trainer fields cannot be empty.": "errorTrainerFieldsEmpty",
  "This class could not be found.": "errorClassNotFound",
  "You already booked this class.": "errorAlreadyBooked",
  "This class is full.": "errorClassFull",
  "There is no active booking to cancel.": "errorNoActiveBooking",
  "Class fields cannot be empty.": "errorClassFieldsEmpty",
  "The current PostgreSQL classes table has no description or location columns. Those fields must remain empty until an approved additive metadata migration is applied.": "errorClassMetadataUnsupported",
  "The PostgreSQL trainers table has no description column.": "errorTrainerDescriptionUnsupported",
  "This class has booking history and cannot be deleted.": "errorHistoryDelete",
  "This account has booking or payment history and cannot be deleted.": "errorHistoryDelete",
  "This account has notification history and cannot be deleted.": "errorHistoryDelete",
  "This account has feedback history and cannot be deleted.": "errorHistoryDelete",
  "A member profile is required before this account can become a member.": "errorProfileMemberOnly",
  "This action is available to member accounts with a member profile.": "errorProfileMemberOnly",
  "Trainer could not be saved; check existing constraints and required contact fields.": "errorDatabaseConstraint",
  "Trainer update conflicts with a database constraint.": "errorDatabaseConstraint",
  "Account could not be saved; check existing constraints.": "errorDatabaseConstraint",
  "Capacity cannot be lower than existing bookings.": "errorCapacityTooLow",
  "Cancel active bookings before deleting this class.": "errorCancelBookingsFirst",
  "This account could not be found.": "errorAccountNotFound",
  "You cannot remove your own admin access.": "errorOwnAdminAccess",
  "You cannot delete your own account.": "errorOwnAccountDelete",
  "Enter a name with at least 2 characters.": "validationName",
  "Enter a valid email address.": "validationEmail",
  "Use at least one letter and one number in your password.": "validationPassword",
  "Enter at least 2 characters.": "validationText",
  "Include a timezone in the class start time.": "validationTimezone",
  "Field required": "validationFieldRequired",
  "This field cannot be empty.": "validationFieldRequired",
};

function errorMessage(reason: unknown, language: Language = "en"): string {
  if (!(reason instanceof ApiError)) return messages[language].networkError;

  const detail = reason.message.replace(/^Value error,\s*/, "").trim();
  const translationKey = apiErrorTranslations[detail];
  if (translationKey) return messages[language][translationKey];

  const minCharacters = detail.match(/^String should have at least (\d+) characters?$/);
  if (minCharacters) {
    return messages[language].validationMinCharacters.replace("{count}", minCharacters[1]);
  }

  const maxCharacters = detail.match(/^String should have at most (\d+) characters?$/);
  if (maxCharacters) {
    return messages[language].validationMaxCharacters.replace("{count}", maxCharacters[1]);
  }

  const minimum = detail.match(/^Input should be greater than or equal to ([\d.-]+)$/);
  if (minimum) return messages[language].validationMinNumber.replace("{count}", minimum[1]);

  const maximum = detail.match(/^Input should be less than or equal to ([\d.-]+)$/);
  if (maximum) return messages[language].validationMaxNumber.replace("{count}", maximum[1]);

  if (detail.startsWith("Input should be a valid integer")) {
    return messages[language].validationInteger;
  }
  if (detail.startsWith("Input should be a valid datetime")) {
    return messages[language].validationDateTime;
  }
  if (detail.startsWith("Input should be a valid string")) {
    return messages[language].validationFieldRequired;
  }

  // Keep unknown server details from appearing in the wrong language.
  return messages[language].errorGeneric;
}

function roleLabel(role: Role, t: Record<string, string>): string {
  return role === "admin" ? t.roleAdmin : role === "staff" ? t.roleStaff : t.roleMember;
}

export default App;
