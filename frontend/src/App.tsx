import { lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, MouseEvent } from "react";
import type { PromoQuote } from "./api";
import { api, ApiError } from "./api";
import {
  selectionAfterBranchChange,
  trainerIsAssignedToBranch,
  trainersForBranch,
} from "./classTrainerFiltering";
import type { TrainerBranchAssignments } from "./classTrainerFiltering";
import { uniqueClassTypeLabels } from "./classTypeLabels";
import AppLayout from "./AppLayout";
import type { AppPage, NavigationItem } from "./AppLayout";
import { canAccessPageForRole } from "./roleAccess";
import { canManageAttendanceForRole, trainerNavigationPages } from "./trainerAttendance";
import MemberPaymentsPage from "./MemberPaymentsPage";
import NotificationsPanel, { NotificationToast, notificationsTitle, useUnreadNotifications } from "./NotificationsPanel";
import SupportChat from "./SupportChat";
const ClassesPage = lazy(() => import("./ClassesPage"));
const ClassDetailsModal = lazy(() => import("./ClassDetailsModal"));
const CheckoutPage = lazy(() => import("./CheckoutPage"));
const TrainersPage = lazy(() => import("./TrainersPage"));
const AdminOverview = lazy(() => import("./AdminOverview"));
const AdminPayments = lazy(() => import("./AdminPayments"));
const PaymentStatsDashboard = lazy(() => import("./PaymentStatsDashboard"));
const DashboardPage = lazy(() => import("./DashboardPage"));
const MemberBookingsPage = lazy(() => import("./MemberBookingsPage"));
const TrainerDashboardPage = lazy(() => import("./TrainerDashboardPage"));
const FeedbackPage = lazy(() => import("./FeedbackPage"));
const BranchesPage = lazy(() => import("./BranchesPage"));
const MembershipsPage = lazy(() => import("./MembershipsPage"));
const MembershipSummary = lazy(() => import("./MembershipsPage").then((module) => ({ default: module.MembershipSummary })));
const PaymentMethodsSection = lazy(() => import("./PaymentMethodsSection"));
const SecurityQuestionSection = lazy(() => import("./SecurityQuestionSection"));
const PasswordRecoveryPage = lazy(() => import("./PasswordRecoveryPage"));
const TrainerBranchesControl = lazy(() => import("./TrainerBranchesControl"));
const GuestPassPage = lazy(() => import("./GuestPassPage"));
const ReviewsPage = lazy(() => import("./ReviewsPage"));
import { messages } from "./i18n";
import { almatyDateKey, almatyDateTimeLocal, almatyDateTimeToUtcIso } from "./dateFormat";
import { canCancelBooking } from "./bookingRules";
import ActionIcon from "./ActionIcon";
import type {
  AuthResult,
  AuthMode,
  Booking,
  BookingHistoryItem,
  Branch,
  ClassDraft,
  GymClass,
  Language,
  Membership,
  MyBookingPayment,
  PaymentChoice,
  PaymentHistoryItem,
  PaymentRecord,
  Role,
  Trainer,
  TrainerDraft,
  User,
} from "./types";

type PersonDraft = { name: string; email: string; password: string; role: Role; trainer_id: number | null };

const TOKEN_KEY = "gym-booking-token";
const LANGUAGE_KEY = "gym-booking-language";
const PENDING_CLASS_KEY = "gym-booking-pending-class";
const appPagePath: Record<AppPage, string> = {
  dashboard: "/dashboard",
  classes: "/classes",
  bookings: "/bookings",
  profile: "/account",
  trainers: "/trainers",
  manageClasses: "/manage/classes",
  users: "/admin/users",
  adminBookings: "/admin/bookings",
  attendance: "/staff/attendance",
  payments: "/payments",
  adminPayments: "/admin/payments",
  notifications: "/notifications",
  support: "/support",
  branches: "/branches",
  memberships: "/memberships",
  guestPass: "/guest-passes",
  reviews: "/reviews",
  recovery: "/forgot-password",
  checkout: "/checkout",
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
  branch_id: null,
  class_type: "",
  difficulty_level: "",
  exact_location: "",
  what_to_bring: "",
  class_rules: "",
  cancellation_policy: "",
};

function localDateTime(isoDate: string): string {
  return almatyDateTimeLocal(isoDate);
}

function localDateKey(isoDate: string): string {
  return almatyDateKey(isoDate);
}

function profileValues(user: User) {
  return { name: user.name, email: user.email, date_of_birth: user.date_of_birth ?? "", phone_number: user.phone_number ?? "", gender: user.gender ?? "" };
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
  if (normalizedPath === "/staff/attendance" || normalizedPath === "/admin/attendance") return "attendance";
  if (normalizedPath === "/payments") return "payments";
  if (normalizedPath === "/admin/payments") return "adminPayments";
  if (normalizedPath === "/notifications") return "notifications";
  if (normalizedPath === "/support" || normalizedPath === "/feedback") return "support";
  if (normalizedPath === "/branches") return "branches";
  if (normalizedPath === "/memberships") return "memberships";
  if (normalizedPath === "/guest-passes" || normalizedPath === "/guest-pass") return "guestPass";
  if (normalizedPath === "/reviews" || normalizedPath === "/class-reviews") return "reviews";
  if (normalizedPath === "/forgot-password" || normalizedPath === "/reset-password") return "recovery";
  if (normalizedPath === "/checkout" || normalizedPath === "/checkout/class") return "checkout";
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

  for (const [englishMessage, key] of Object.entries(apiErrorTranslations)) {
    if (message === englishMessage || message === source[key]) return target[key];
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
  const classRequestIdRef = useRef(0);
  const peopleSearchRequestRef = useRef(0);
  const searchResultSequenceRef = useRef(0);
  const loadedClassSearchRef = useRef<string | null>(null);
  const classRequestsRef = useRef(new Map<string, Promise<GymClass[]>>());
  languageRef.current = language;
  const [page, setPage] = useState<AppPage>(() => pageFromPath(window.location.pathname, window.location.hash));
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) ?? "");
  const initialTokenRef = useRef(token);
  const [user, setUser] = useState<User | null>(null);
  const [classes, setClasses] = useState<GymClass[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchesLoading, setBranchesLoading] = useState(false);
  const [branchesError, setBranchesError] = useState("");
  const [trainers, setTrainers] = useState<Trainer[]>([]);
  const [trainersLoading, setTrainersLoading] = useState(false);
  const [trainerBranchAssignments, setTrainerBranchAssignments] = useState<TrainerBranchAssignments>({});
  const [trainerBranchAssignmentsStatus, setTrainerBranchAssignmentsStatus] = useState<"idle" | "loading" | "loaded" | "error">("idle");
  const [trainerBranchAssignmentsError, setTrainerBranchAssignmentsError] = useState("");
  const [trainerBranchAssignmentsReload, setTrainerBranchAssignmentsReload] = useState(0);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [bookingHistory, setBookingHistory] = useState<BookingHistoryItem[]>([]);
  const [bookingHistoryError, setBookingHistoryError] = useState("");
  const [bookingHistoryLoading, setBookingHistoryLoading] = useState(false);
  const [memberMemberships, setMemberMemberships] = useState<Membership[]>([]);
  const [bookingsLoading, setBookingsLoading] = useState(false);
  const [payments, setPayments] = useState<MyBookingPayment[]>([]);
  const [paymentsLoading, setPaymentsLoading] = useState(false);
  const [paymentsError, setPaymentsError] = useState("");
  const [paymentHistory, setPaymentHistory] = useState<PaymentHistoryItem[]>([]);
  const [paymentHistoryLoading, setPaymentHistoryLoading] = useState(false);
  const [paymentHistoryError, setPaymentHistoryError] = useState("");
  const [users, setUsers] = useState<User[]>([]);
  const [trainerRoleDrafts, setTrainerRoleDrafts] = useState<Record<number, number | "">>({});
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [search, setSearch] = useState("");
  const [trainerOpenRequest, setTrainerOpenRequest] = useState<{ id: number; sequence: number } | null>(null);
  const [branchFocusId, setBranchFocusId] = useState<number | null>(null);
  const [classDateFilter, setClassDateFilter] = useState("");
  const [classTrainerFilter, setClassTrainerFilter] = useState("");
  const [classTypeFilter, setClassTypeFilter] = useState("");
  const [classDifficultyFilter, setClassDifficultyFilter] = useState("");
  const [classBranchFilter, setClassBranchFilter] = useState("");
  const [classSortOrder, setClassSortOrder] = useState<"asc" | "desc">("asc");
  const [selectedClass, setSelectedClass] = useState<GymClass | null>(null);
  const [classDetailsLoading, setClassDetailsLoading] = useState(false);
  const [classDetailsError, setClassDetailsError] = useState("");
  const [checkoutClass, setCheckoutClass] = useState<GymClass | null>(null);
  const [checkoutLoading, setCheckoutLoading] = useState(false);
  const [checkoutError, setCheckoutError] = useState("");
  const [checkoutNotice, setCheckoutNotice] = useState("");
  const [peopleSearch, setPeopleSearch] = useState("");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authDateOfBirth, setAuthDateOfBirth] = useState("");
  const [authPhone, setAuthPhone] = useState("");
  const [authGender, setAuthGender] = useState("");
  const [authTermsAccepted, setAuthTermsAccepted] = useState(false);
  const [authPrivacyAccepted, setAuthPrivacyAccepted] = useState(false);
  const [authMarketingOptIn, setAuthMarketingOptIn] = useState(false);
  const [classDraft, setClassDraft] = useState<ClassDraft>(emptyClass);
  const [personDraft, setPersonDraft] = useState<PersonDraft>({
    name: "",
    email: "",
    password: "",
    role: "staff",
    trainer_id: null,
  });
  const [editingClassId, setEditingClassId] = useState<number | null>(null);
  const [showClassForm, setShowClassForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [classesLoading, setClassesLoading] = useState(true);
  const [authBootstrapError, setAuthBootstrapError] = useState("");
  const [authBootstrapRetry, setAuthBootstrapRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [classesLoadError, setClassesLoadError] = useState("");
  const [authError, setAuthError] = useState("");
  const [notice, setNotice] = useState("");
  // Week 14: success messages (e.g. "Welcome back") hide by themselves.
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 5000);
    return () => window.clearTimeout(timer);
  }, [notice]);
  const [dashboardError, setDashboardError] = useState("");
  const [dashboardNotice, setDashboardNotice] = useState("");
  const [paymentNotice, setPaymentNotice] = useState("");
  const [profileDraft, setProfileDraft] = useState({ name: "", email: "", date_of_birth: "", phone_number: "", gender: "" });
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
  const classesRef = useRef(classes);
  classesRef.current = classes;
  const checkoutMissingRef = useRef(t.checkoutClassMissing);
  checkoutMissingRef.current = t.checkoutClassMissing;
  const isManager = user?.role === "staff" || user?.role === "admin";
  const isAdmin = user?.role === "admin";
  // Week 14: download the admin page code in the background right after an
  // admin signs in, so opening each tab does not wait for its first download.
  useEffect(() => {
    if (!isAdmin) return;
    const timer = window.setTimeout(() => {
      void Promise.all([
        import("./AdminOverview"), import("./AdminPayments"), import("./PaymentStatsDashboard"),
        import("./ClassesPage"), import("./TrainersPage"), import("./BranchesPage"),
        import("./MembershipsPage"), import("./FeedbackPage"), import("./ReviewsPage"),
        import("./GuestPassPage"),
      ]).catch(() => undefined);
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [isAdmin]);
  useEffect(() => {
    if (!trainerOpenRequest || !isManager || page !== "trainers" || trainersLoading) return;
    const target = document.getElementById(`managed-trainer-${trainerOpenRequest.id}`);
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.focus({ preventScroll: true });
    setTrainerOpenRequest(null);
  }, [trainerOpenRequest, isManager, page, trainersLoading, trainers]);
  const classDraftTrainerId = useMemo(() => {
    if (classDraft.trainer_id !== null) return classDraft.trainer_id;
    const normalizedName = classDraft.trainer.trim().replace(/\s+/g, " ").toLocaleLowerCase();
    if (!normalizedName) return null;
    return trainers.find((trainer) => trainer.full_name.trim().replace(/\s+/g, " ").toLocaleLowerCase() === normalizedName)?.id ?? null;
  }, [classDraft.trainer, classDraft.trainer_id, trainers]);
  const classDraftBranchTrainers = useMemo(
    () => trainersForBranch(trainers, classDraft.branch_id, trainerBranchAssignments),
    [classDraft.branch_id, trainerBranchAssignments, trainers],
  );
  const pageTitle = page === "dashboard" ? (user?.role === "trainer" ? t.trainerDashboardTitle : user ? t.dashboard : t.home)
    : page === "classes" ? t.classes
      : page === "bookings" ? t.myBookings
        : page === "profile" ? t.myAccount
          : page === "trainers" ? t.trainers
            : page === "manageClasses" ? t.classes
              : page === "users" ? t.users
                  : page === "adminBookings" ? t.allBookings
                    : page === "attendance" ? t.staffAttendanceTitle
                  : page === "notifications" ? notificationsTitle(language)
                    : page === "support" ? (isAdmin ? t.feedbackInboxTitle : t.support)
                      : page === "branches" ? t.branches
                        : page === "memberships" ? t.memberships
                        : page === "guestPass" ? t.guestPassTitle
                          : page === "reviews" ? t.classReviews
                          : page === "recovery" ? t.recoveryEmailTitle
                          : page === "checkout" ? t.checkoutTitle
                      : t.payments;
  const pageAccessAllowed = canAccessPage(page);
  const [unreadNotifications, refreshUnreadNotifications] = useUnreadNotifications(user ? token : "", page);
  const navigation = useMemo<NavigationItem[]>(() => {
    const notificationsItem: NavigationItem = { page: "notifications", label: notificationsTitle(language), href: appPagePath.notifications, badge: unreadNotifications };
    const supportItem: NavigationItem = { page: "support", label: t.support, href: appPagePath.support };
    const dashboardItem: NavigationItem = { page: "dashboard", label: user ? (user.role === "trainer" ? t.trainerDashboardTitle : t.dashboard) : t.home, href: appPagePath.dashboard, group: "discover" };
    const base: NavigationItem[] = [
      dashboardItem,
      { page: "classes", label: t.classes, href: appPagePath.classes, group: "discover" },
      { page: "trainers", label: t.trainers, href: appPagePath.trainers, group: "discover" },
      { page: "branches", label: t.branches, href: appPagePath.branches, group: "discover" },
    ];
    const managementBase: NavigationItem[] = [
      dashboardItem,
      { page: "manageClasses", label: t.classes, href: appPagePath.manageClasses, group: "discover" },
      { page: "trainers", label: t.manageTrainers, href: appPagePath.trainers, group: "discover" },
      { page: "branches", label: t.branches, href: appPagePath.branches, group: "discover" },
    ];
    if (user?.role === "member") {
      return [
        ...base,
        { page: "bookings", label: t.myBookings, href: appPagePath.bookings, group: "activity" },
        { page: "payments", label: t.payments, href: appPagePath.payments, group: "activity" },
        { page: "memberships", label: t.memberships, href: appPagePath.memberships, group: "activity" },
        { ...notificationsItem, group: "activity" },
        { ...supportItem, group: "activity" },
        { page: "guestPass", label: t.guestPassTitle, href: appPagePath.guestPass, group: "activity" },
        { page: "reviews", label: t.classReviews, href: appPagePath.reviews, group: "activity" },
      ];
    }
    if (user?.role === "staff") {
      return [
        ...managementBase,
        { page: "attendance", label: t.staffAttendanceTitle, href: appPagePath.attendance, group: "management" },
        { page: "memberships", label: t.memberships, href: appPagePath.memberships, group: "management" },
        { ...notificationsItem, group: "activity" },
      ];
    }
    if (user?.role === "admin") {
      return [
        ...managementBase,
        { page: "users", label: t.users, href: appPagePath.users, group: "management" },
        { page: "adminBookings", label: t.allBookings, href: appPagePath.adminBookings, group: "management" },
        { page: "attendance", label: t.staffAttendanceTitle, href: appPagePath.attendance, group: "management" },
        { page: "adminPayments", label: t.payments, href: appPagePath.adminPayments, group: "management" },
        { page: "memberships", label: t.memberships, href: appPagePath.memberships, group: "management" },
        { page: "support", label: t.feedbackInboxTitle, href: appPagePath.support, group: "management" },
        { ...notificationsItem, group: "activity" },
        { page: "guestPass", label: t.guestPassTitle, href: appPagePath.guestPass, group: "activity" },
      ];
    }
    if (user?.role === "trainer") {
      return trainerNavigationPages.map((navPage) => ({
        page: navPage,
        label: navPage === "dashboard" ? t.trainerDashboardTitle : notificationsTitle(language),
        href: appPagePath[navPage],
        group: navPage === "dashboard" ? "discover" : "activity",
      }));
    }
    return user ? base : base.map((item) => item.page === "dashboard" ? { ...item, label: t.home } : item);
  }, [t.allBookings, t.classes, t.dashboard, t.home, t.myBookings, t.payments, t.trainers, t.manageTrainers, t.users, t.branches, t.memberships, t.guestPassTitle, t.classReviews, t.feedbackInboxTitle, t.trainerDashboardTitle, t.staffAttendanceTitle, user, language, unreadNotifications]);

  function canAccessPage(targetPage: AppPage): boolean {
    return canAccessPageForRole(user?.role ?? null, targetPage);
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
            (booking.status === "booked" || booking.status === "confirmed") &&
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
        const startsAt = Date.parse(gymClass.starts_at);
        if (page !== "manageClasses" && Number.isFinite(startsAt) && startsAt < Date.now()) return false;
        if (classDateFilter && localDateKey(gymClass.starts_at) !== classDateFilter) return false;
        if (classTrainerFilter) {
          if (!selectedTrainer) return false;
          if (gymClass.trainer_id != null && String(gymClass.trainer_id) !== classTrainerFilter) return false;
          if (gymClass.trainer_id == null && gymClass.trainer.trim().toLocaleLowerCase() !== selectedTrainerName) return false;
        }
        if (selectedType && gymClass.class_type?.trim().toLocaleLowerCase() !== selectedType) return false;
        if (classDifficultyFilter && gymClass.difficulty_level?.trim().toLocaleLowerCase() !== classDifficultyFilter.toLocaleLowerCase()) return false;
        if (classBranchFilter && String(gymClass.branch_id ?? "") !== classBranchFilter) return false;
        return true;
      })
      .sort((first, second) => (Date.parse(first.starts_at) - Date.parse(second.starts_at)) * (classSortOrder === "asc" ? 1 : -1));
  }, [classDateFilter, classSortOrder, classTrainerFilter, classTypeFilter, classDifficultyFilter, classBranchFilter, classes, trainers, page]);

  const classTypes = useMemo(() =>
    uniqueClassTypeLabels(classes.map((item) => item.class_type)),
  [classes]);

  const classDifficulties = useMemo(() =>
    Array.from(new Set(classes.map((item) => item.difficulty_level?.trim()).filter((value): value is string => Boolean(value))))
      .sort((first, second) => first.localeCompare(second)),
  [classes]);

  const loadClasses = useCallback(async (phrase: string, force = false) => {
    const query = phrase.trim();
    if (!force && loadedClassSearchRef.current === query) return;

    const requestId = ++classRequestIdRef.current;
    setClassesLoading(true);
    setClassesLoadError("");
    let pending = classRequestsRef.current.get(query);
    if (!pending) {
      pending = api.classes(query);
      classRequestsRef.current.set(query, pending);
      void pending.finally(() => {
        if (classRequestsRef.current.get(query) === pending) classRequestsRef.current.delete(query);
      }).catch(() => undefined);
    }

    try {
      const items = await pending;
      if (requestId !== classRequestIdRef.current) return;
      setClasses(items);
      loadedClassSearchRef.current = query;
      setClassesLoadError("");
    } catch (reason) {
      if (requestId !== classRequestIdRef.current) return;
      const message = errorMessage(reason, languageRef.current);
      setClassesLoadError(message);
    } finally {
      if (requestId === classRequestIdRef.current) setClassesLoading(false);
    }
  }, []);

  async function openClassDetailsById(classId: number, preview?: GymClass) {
    setSelectedClass(preview ?? null);
    setClassDetailsError("");
    setClassDetailsLoading(true);
    try {
      setSelectedClass(await api.classDetails(classId));
    } catch (reason) {
      setClassDetailsError(errorMessage(reason, language));
    } finally {
      setClassDetailsLoading(false);
    }
  }

  function openClassDetails(gymClass: GymClass) {
    void openClassDetailsById(gymClass.id, gymClass);
  }

  function openCheckout(gymClass: GymClass) {
    setSelectedClass(null);
    setCheckoutClass(gymClass);
    setCheckoutError("");
    setCheckoutNotice("");
    window.history.pushState({}, "", `${appPagePath.checkout}?class_id=${gymClass.id}`);
    setPage("checkout");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function startClassCheckout(choice: PaymentChoice, promo?: PromoQuote): Promise<PaymentRecord | null> {
    if (!token || !checkoutClass) return null;
    setBusy(true);
    setCheckoutError("");
    setCheckoutNotice("");
    try {
      let payment: PaymentRecord;
      try {
        payment = await api.demoPayClass(token, checkoutClass.id, choice, promo);
      } catch (reason) {
        setCheckoutError(errorMessage(reason, language));
        return null;
      }
      // The checkout response confirms the transaction is persisted. A later
      // refresh failure must not make a completed payment look unsuccessful.
      try { await refresh(); } catch { /* The receipt remains authoritative; retry on the next page visit. */ }
      try { setCheckoutClass(await api.classDetails(checkoutClass.id)); }
      catch { /* Keep the class snapshot if the refresh is temporarily unavailable. */ }
      return payment;
    } finally {
      setBusy(false);
    }
  }

  function backToCheckoutClass() {
    const selected = checkoutClass;
    navigateToPage("classes");
    if (selected) openClassDetails(selected);
  }

  const loadTrainers = useCallback(async () => {
    setTrainersLoading(true);
    setTrainerError("");
    try {
      setTrainers(await api.trainers());
      setTrainerError("");
    } catch (reason) {
      setTrainerError(errorMessage(reason, languageRef.current));
    } finally {
      setTrainersLoading(false);
    }
  }, []);

  const loadBranches = useCallback(async () => {
    setBranchesLoading(true);
    setBranchesError("");
    try { setBranches(await api.branches()); }
    catch (reason) { setBranches([]); setBranchesError(errorMessage(reason, languageRef.current)); }
    finally { setBranchesLoading(false); }
  }, []);

  const loadBookingHistory = useCallback(async (activeToken: string) => {
    setBookingHistoryLoading(true);
    try {
      setBookingHistory(await api.bookingHistory(activeToken));
      setBookingHistoryError("");
    } catch (reason) {
      setBookingHistory([]);
      setBookingHistoryError(errorMessage(reason, languageRef.current));
    } finally {
      setBookingHistoryLoading(false);
    }
  }, []);

  const loadPaymentHistory = useCallback(async (activeToken: string) => {
    setPaymentHistoryLoading(true);
    try {
      setPaymentHistory(await api.paymentHistory(activeToken));
      setPaymentHistoryError("");
    } catch (reason) {
      setPaymentHistory([]);
      setPaymentHistoryError(errorMessage(reason, languageRef.current));
    } finally {
      setPaymentHistoryLoading(false);
    }
  }, []);

  const loadMemberPayments = useCallback(async (activeToken: string) => {
    setPaymentsLoading(true);
    setPaymentsError("");
    try {
      setPayments(await api.myPayments(activeToken));
    } catch (reason) {
      setPayments([]);
      setPaymentsError(errorMessage(reason, languageRef.current));
    } finally {
      setPaymentsLoading(false);
    }
  }, []);

  const loadBookings = useCallback(async (activeToken: string) => {
    setBookingsLoading(true);
    setDashboardError("");
    try {
      const items = await api.bookings(activeToken);
      setBookings(items);
    } catch (reason) {
      setBookings([]);
      setDashboardError(errorMessage(reason, languageRef.current));
    } finally {
      setBookingsLoading(false);
    }
  }, []);

  const loadPeople = useCallback(async (activeToken: string, phrase: string) => {
    const requestId = ++peopleSearchRequestRef.current;
    try {
      const people = await api.users(activeToken, phrase);
      if (requestId === peopleSearchRequestRef.current) setUsers(people);
    } catch (reason) {
      if (requestId === peopleSearchRequestRef.current) setError(errorMessage(reason, languageRef.current));
    }
  }, []);

  const refresh = useCallback(async () => {
    const refreshTasks: Promise<unknown>[] = [
      loadClasses(page === "classes" || page === "manageClasses" ? search : "", true),
    ];
    if (token && user?.role === "member") {
      refreshTasks.push(loadBookings(token));
      if (page === "bookings") refreshTasks.push(loadBookingHistory(token));
      if (page === "dashboard" || page === "payments") refreshTasks.push(loadPaymentHistory(token));
    }
    await Promise.all(refreshTasks);
  }, [loadBookingHistory, loadBookings, loadClasses, loadPaymentHistory, page, search, token, user?.role]);

  useEffect(() => {
    const previousLanguage = previousLanguageRef.current;
    if (previousLanguage === language) return;
    setError((current) => localizeStoredMessage(current, previousLanguage, language));
    setAuthBootstrapError((current) => localizeStoredMessage(current, previousLanguage, language));
    setClassesLoadError((current) => localizeStoredMessage(current, previousLanguage, language));
    setClassDetailsError((current) => localizeStoredMessage(current, previousLanguage, language));
    setCheckoutError((current) => localizeStoredMessage(current, previousLanguage, language));
    setBookingHistoryError((current) => localizeStoredMessage(current, previousLanguage, language));
    setPaymentHistoryError((current) => localizeStoredMessage(current, previousLanguage, language));
    setPaymentsError((current) => localizeStoredMessage(current, previousLanguage, language));
    setAuthError((current) => localizeStoredMessage(current, previousLanguage, language));
    setNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setDashboardError((current) => localizeStoredMessage(current, previousLanguage, language));
    setDashboardNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setPaymentNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setCheckoutNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setProfileError((current) => localizeStoredMessage(current, previousLanguage, language));
    setProfileNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setSecurityError((current) => localizeStoredMessage(current, previousLanguage, language));
    setSecurityNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerBranchAssignmentsError((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerError((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    previousLanguageRef.current = language;
  }, [language]);

  useEffect(() => {
    localStorage.setItem(LANGUAGE_KEY, language);
    document.documentElement.lang = language === "kk" ? "kk-KZ" : language;
    document.title = page === "dashboard" ? (user ? t.dashboardPageTitle : t.homePageTitle)
      : page === "classes" ? t.classesPageTitle
        : page === "bookings" ? t.bookingsPageTitle
          : page === "checkout" ? t.checkoutPageTitle
          : page === "profile" ? t.accountPageTitle
            : page === "branches" ? t.branchesPageTitle
              : page === "memberships" ? t.membershipsPageTitle
                : page === "recovery" ? t.recoveryPageTitle
            : page === "trainers" ? t.trainersPageTitle
              : page === "manageClasses" ? t.manageClassesPageTitle
                : page === "users" ? t.usersPageTitle
                  : page === "adminBookings" ? t.adminBookingsPageTitle
                    : page === "support" ? t.supportPageTitle
                      : t.paymentsPageTitle;
    document
      .querySelector<HTMLMetaElement>('meta[name="description"]')
      ?.setAttribute("content", t.pageDescription);
  }, [language, page, user, t.accountPageTitle, t.adminBookingsPageTitle, t.bookingsPageTitle, t.checkoutPageTitle, t.branchesPageTitle, t.membershipsPageTitle, t.recoveryPageTitle, t.classesPageTitle, t.dashboardPageTitle, t.homePageTitle, t.manageClassesPageTitle, t.pageDescription, t.paymentsPageTitle, t.trainersPageTitle, t.usersPageTitle]);

  useEffect(() => {
    if (page !== "payments") return;
    const params = new URLSearchParams(window.location.search);
    const checkoutStatus = params.get("checkout");
    if (!checkoutStatus) return;
    const paymentId = Number(params.get("payment_id") || 0);
    window.history.replaceState({}, "", window.location.pathname);
    let active = true;
    async function finalizeCheckoutReturn() {
      if (checkoutStatus === "cancelled" && token && paymentId > 0) {
        try {
          await api.cancelCheckout(token, paymentId);
          if (active) setPaymentNotice(t.checkoutCancelled);
        } catch (reason) {
          if (active) setPaymentNotice(errorMessage(reason, languageRef.current));
        }
      } else if (active) {
        setPaymentNotice(checkoutStatus === "success" ? t.demoPaymentMustUseApp : t.checkoutCancelled);
      }
      if (token && user?.role === "member") await loadBookings(token);
    }
    void finalizeCheckoutReturn();
    return () => { active = false; };
  }, [loadBookings, page, t.checkoutCancelled, t.paymentPending, token, user?.role]);

  useEffect(() => {
    function syncPageFromLocation() {
      setPage(pageFromPath(window.location.pathname, window.location.hash));
    }
    window.addEventListener("popstate", syncPageFromLocation);
    return () => window.removeEventListener("popstate", syncPageFromLocation);
  }, []);

  useEffect(() => {
    if (page !== "checkout") return;
    const classId = Number(new URLSearchParams(window.location.search).get("class_id"));
    if (!Number.isInteger(classId) || classId <= 0) {
      setCheckoutClass(null);
      setCheckoutError(checkoutMissingRef.current);
      return;
    }
    let active = true;
    const preview = classesRef.current.find((item) => item.id === classId) ?? null;
    setCheckoutClass(preview);
    setCheckoutLoading(true);
    setCheckoutError("");
    api.classDetails(classId)
      .then((item) => { if (active) setCheckoutClass(item); })
      .catch((reason) => { if (active) setCheckoutError(errorMessage(reason, languageRef.current)); })
      .finally(() => { if (active) setCheckoutLoading(false); });
    return () => { active = false; };
  }, [page]);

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
    if (loading || pageAccessAllowed || (token && !user && authBootstrapError)) return;
    if (!user) {
      if (page === "checkout") {
        const classId = new URLSearchParams(window.location.search).get("class_id");
        if (classId && /^\d+$/.test(classId)) sessionStorage.setItem(PENDING_CLASS_KEY, classId);
      }
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("dashboard", "account-card", true);
    } else {
      setError(t.errorNoPermission);
      navigateToPage("dashboard", undefined, true);
    }
  }, [authBootstrapError, loading, page, pageAccessAllowed, t.errorNoPermission, t.loginRequired, token, user]);

  useEffect(() => {
    let active = true;
    async function start() {
      setLoading(true);
      setAuthBootstrapError("");
      const startupToken = initialTokenRef.current;
      void loadClasses("");
      try {
        if (startupToken) {
          const profile = await api.me(startupToken);
          if (!active) return;
          setUser(profile);
          setProfileDraft(profileValues(profile));
          if (profile.role === "member") void loadBookings(startupToken);
        }
      } catch (reason) {
        if (!active) return;
        if (reason instanceof ApiError && reason.status === 401) {
          localStorage.removeItem(TOKEN_KEY);
          setToken("");
          setUser(null);
          setBookings([]);
          setBookingHistory([]);
          setAuthError(errorMessage(reason, languageRef.current));
        } else {
          // A network or server outage is not proof that a saved session is
          // invalid. Keep the token and let the user retry the profile check.
          setAuthBootstrapError(errorMessage(reason, languageRef.current));
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void start();
    return () => {
      active = false;
    };
  }, [authBootstrapRetry, loadBookings, loadClasses]);

  useEffect(() => {
    if (page !== "classes" && page !== "manageClasses") return;
    const searchApplies = page === "classes" || page === "manageClasses";
    const timer = window.setTimeout(() => void loadClasses(searchApplies ? search : ""), 180);
    return () => window.clearTimeout(timer);
  }, [loadClasses, page, search]);

  useEffect(() => {
    if (!token || !isAdmin) {
      peopleSearchRequestRef.current += 1;
      setUsers([]);
      return;
    }
    const timer = window.setTimeout(() => void loadPeople(token, peopleSearch), 180);
    return () => window.clearTimeout(timer);
  }, [isAdmin, loadPeople, peopleSearch, token]);

  useEffect(() => {
    void loadTrainers();
  }, [loadTrainers]);

  useEffect(() => {
    if (page !== "manageClasses" || !showClassForm || trainersLoading) return;
    let active = true;
    setTrainerBranchAssignments({});
    setTrainerBranchAssignmentsError("");
    setTrainerBranchAssignmentsStatus("loading");

    if (trainers.length === 0) {
      setTrainerBranchAssignmentsStatus("loaded");
      return () => { active = false; };
    }

    void Promise.all(trainers.map(async (trainer) => {
      const assignedBranches = await api.trainerBranches(trainer.id);
      return [trainer.id, assignedBranches.map((branch) => branch.id)] as const;
    }))
      .then((entries) => {
        if (active) {
          setTrainerBranchAssignments(Object.fromEntries(entries));
          setTrainerBranchAssignmentsStatus("loaded");
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setTrainerBranchAssignmentsError(errorMessage(reason, languageRef.current));
          setTrainerBranchAssignmentsStatus("error");
        }
      });

    return () => { active = false; };
  }, [page, showClassForm, trainerBranchAssignmentsReload, trainers, trainersLoading]);

  useEffect(() => {
    if (page !== "manageClasses" || !showClassForm || trainerBranchAssignmentsStatus !== "loaded") return;
    setClassDraft((current) => {
      const normalizedName = current.trainer.trim().replace(/\s+/g, " ").toLocaleLowerCase();
      const resolvedTrainerId = current.trainer_id ?? (
        normalizedName
          ? trainers.find((trainer) => trainer.full_name.trim().replace(/\s+/g, " ").toLocaleLowerCase() === normalizedName)?.id ?? null
          : null
      );
      if (resolvedTrainerId === null || trainerIsAssignedToBranch(resolvedTrainerId, current.branch_id, trainerBranchAssignments)) {
        return current;
      }
      return { ...current, trainer: "", trainer_id: null };
    });
  }, [page, showClassForm, trainerBranchAssignments, trainerBranchAssignmentsStatus, trainers]);

  useEffect(() => {
    if ((page === "dashboard" && !user) || page === "classes" || page === "manageClasses" || page === "memberships" || page === "trainers") void loadBranches();
  }, [loadBranches, page, user?.role]);

  useEffect(() => {
    if (page !== "payments" || !token || user?.role !== "member") return;
    void loadMemberPayments(token);
  }, [loadMemberPayments, page, token, user?.role]);

  useEffect(() => {
    if (!token || user?.role !== "member") {
      setBookingHistory([]);
      setPaymentHistory([]);
      return;
    }
    if (page === "bookings") void loadBookingHistory(token);
    if (page === "dashboard" || page === "payments") void loadPaymentHistory(token);
  }, [loadBookingHistory, loadPaymentHistory, page, token, user?.role]);

  useEffect(() => {
    let active = true;
    if (!token || user?.role !== "member") {
      setMemberMemberships([]);
      return;
    }
    if (page !== "classes" && page !== "dashboard") return;
    // Refresh when returning to class browsing so recent membership purchases
    // are available to the booking details modal.
    api.myMemberships(token)
      .then((items) => { if (active) setMemberMemberships(items); })
      .catch(() => { if (active) setMemberMemberships([]); });
    return () => { active = false; };
  }, [page, token, user?.role]);

  function storeSession(result: AuthResult) {
    localStorage.setItem(TOKEN_KEY, result.access_token);
    setToken(result.access_token);
    setUser(result.user);
    setProfileDraft(profileValues(result.user));
    setProfileEditing(false);
    setProfileError("");
    setProfileNotice("");
    setAuthBootstrapError("");
    setAuthPassword("");
    setNotice(t.welcome + ", " + result.user.name.split(" ")[0] + ".");
    setError("");
    setAuthError("");
    setDashboardError("");
    setDashboardNotice("");
    setPaymentNotice("");
    if (result.user.role === "member") void loadBookings(result.access_token);
    const pendingClassId = Number(sessionStorage.getItem(PENDING_CLASS_KEY));
    if (Number.isInteger(pendingClassId) && pendingClassId > 0) {
      sessionStorage.removeItem(PENDING_CLASS_KEY);
      navigateToPage("classes");
      const preview = classes.find((item) => item.id === pendingClassId);
      void openClassDetailsById(pendingClassId, preview);
    }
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
          : await api.register({
              name: authName, email: authEmail, password: authPassword,
              date_of_birth: authDateOfBirth, phone_number: authPhone, gender: authGender,
              terms_accepted: authTermsAccepted, privacy_accepted: authPrivacyAccepted,
              marketing_opt_in: authMarketingOptIn,
            });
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
    setAuthBootstrapError("");
      setBookings([]);
      setBookingHistory([]);
      setBookingHistoryError("");
      setPayments([]);
      setProfileDraft({ name: "", email: "", date_of_birth: "", phone_number: "", gender: "" });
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
    setProfileDraft(profileValues(user));
    setProfileError("");
    setProfileNotice("");
    setProfileEditing(true);
  }

  function cancelProfileEdit() {
    if (user) setProfileDraft(profileValues(user));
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
      const updated = await api.updateProfile(token, {
        name: profileDraft.name,
        email: profileDraft.email,
        date_of_birth: profileDraft.date_of_birth || null,
        phone_number: profileDraft.phone_number || null,
        gender: profileDraft.gender || null,
      });
      setUser(updated);
      setProfileDraft(profileValues(updated));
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
    membershipId?: number,
    guestPassCode?: string,
  ): Promise<boolean> {
    const showError = feedbackArea === "dashboard" ? setDashboardError : setError;
    const showNotice = feedbackArea === "dashboard" ? setDashboardNotice : setNotice;
    if (!token) {
      sessionStorage.setItem(PENDING_CLASS_KEY, String(gymClass.id));
      showError(t.signInToBook + ".");
      showNotice("");
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("dashboard", "account-card");
      return false;
    }
    const isCancellation = bookedClassIds.has(gymClass.id);
    if (isCancellation && !canCancelBooking(gymClass.starts_at)) {
      showError(t.cancellationUnavailableAfterStart);
      showNotice("");
      return false;
    }
    setBusy(true);
    if (selectedClass?.id === gymClass.id) setClassDetailsError("");
    showError("");
    showNotice("");
    try {
      if (isCancellation) {
        await api.cancel(token, gymClass.id);
      } else if (!membershipId && !guestPassCode && Number(gymClass.price ?? 0) > 0) {
        openCheckout(gymClass);
        return true;
      } else {
        await api.book(token, gymClass.id, membershipId, guestPassCode);
      }
      showNotice(
        (isCancellation ? t.cancellationSuccess : guestPassCode ? t.guestPassBookingSuccess : t.bookingSuccess) +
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
      await loadClasses(search, true);
      await loadBookings(token);
      return false;
    } finally {
      setBusy(false);
    }
  }

  function handleClassAction(gymClass: GymClass, membershipId?: number, guestPassCode?: string): Promise<boolean> {
    if (!user) return toggleBooking(gymClass);
    if (bookedClassIds.has(gymClass.id)) return toggleBooking(gymClass);
    const price = gymClass.price == null ? null : Number(gymClass.price);
    if (!guestPassCode && membershipId == null && price != null && Number.isFinite(price) && price > 0) {
      openCheckout(gymClass);
      return Promise.resolve(true);
    }
    return toggleBooking(gymClass, "schedule", membershipId, guestPassCode);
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
      branch_id: gymClass.branch_id ?? null,
      class_type: gymClass.class_type ?? "",
      difficulty_level: gymClass.difficulty_level ?? "",
      exact_location: gymClass.exact_location ?? gymClass.location ?? "",
      what_to_bring: gymClass.what_to_bring ?? "",
      class_rules: gymClass.class_rules ?? "",
      cancellation_policy: gymClass.cancellation_policy ?? "",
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
    if (classDraft.branch_id === null) {
      setError(t.chooseBranchBeforeTrainer);
      return;
    }
    if (trainerBranchAssignmentsStatus !== "loaded") {
      setError(trainerBranchAssignmentsError || t.trainerBranchAssignmentsLoadFailed);
      return;
    }
    if (classDraftTrainerId === null) {
      setError(t.selectTrainer);
      return;
    }
    if (!trainerIsAssignedToBranch(classDraftTrainerId, classDraft.branch_id, trainerBranchAssignments)) {
      setError(t.trainerNotAssignedToBranch);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const payload = {
        ...classDraft,
        starts_at: almatyDateTimeToUtcIso(classDraft.starts_at),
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
      const createdUser = await api.createUser(token, personDraft);
      setPersonDraft({ name: "", email: "", password: "", role: "staff", trainer_id: null });
      setNotice(createdUser.username ? `${t.accountCreated} ${t.username}: ${createdUser.username}` : t.accountCreated);
      await loadPeople(token, peopleSearch);
    } catch (reason) {
      setError(errorMessage(reason, language));
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(target: User, role: Role) {
    if (!token) return;
    if (role === "trainer") {
      setTrainerRoleDrafts((current) => ({ ...current, [target.id]: target.trainer_id ?? "" }));
      return;
    }
    setError("");
    try {
      const updated = await api.updateUserRole(token, target.id, role);
      setUsers((current) => current.map((person) => (person.id === target.id ? updated : person)));
      setTrainerRoleDrafts((current) => {
        const next = { ...current };
        delete next[target.id];
        return next;
      });
    } catch (reason) {
      setError(errorMessage(reason, language));
    }
  }

  async function saveTrainerRole(target: User) {
    if (!token) return;
    const trainerId = trainerRoleDrafts[target.id];
    if (typeof trainerId !== "number") {
      setError(t.selectTrainerAccount);
      return;
    }
    setError("");
    try {
      const updated = await api.updateUserRole(token, target.id, "trainer", trainerId);
      setUsers((current) => current.map((person) => person.id === target.id ? updated : person));
      setTrainerRoleDrafts((current) => {
        const next = { ...current };
        delete next[target.id];
        return next;
      });
    } catch (reason) {
      setError(errorMessage(reason, language));
    }
  }

  async function togglePersonStatus(target: User) {
    if (!token || target.id === user?.id) return;
    const nextActive = target.is_active === false;
    const prompt = nextActive ? t.confirmActivatePerson : t.confirmDeactivatePerson;
    if (!window.confirm(prompt)) return;
    setError("");
    setNotice("");
    try {
      const updated = await api.setUserActive(token, target.id, nextActive);
      setUsers((current) => current.map((person) => person.id === target.id ? updated : person));
      setNotice(nextActive ? t.personActivated : t.personDeactivated);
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
    } catch (reason) {
      setError(errorMessage(reason, language));
    }
  }

  function updateClassDraft(field: Exclude<keyof ClassDraft, "trainer_id">, value: string) {
    if (field === "branch_id") {
      const nextBranchId = value === "" ? null : Number(value);
      setClassDraft((current) => {
        if (trainerBranchAssignmentsStatus !== "loaded") {
          return { ...current, branch_id: nextBranchId };
        }
        const normalizedName = current.trainer.trim().replace(/\s+/g, " ").toLocaleLowerCase();
        const resolvedTrainerId = current.trainer_id ?? (
          normalizedName
            ? trainers.find((trainer) => trainer.full_name.trim().replace(/\s+/g, " ").toLocaleLowerCase() === normalizedName)?.id ?? null
            : null
        );
        const nextSelection = selectionAfterBranchChange(
          { trainer_id: resolvedTrainerId, trainer: current.trainer },
          current.branch_id,
          nextBranchId,
          trainerBranchAssignments,
        );
        return { ...current, branch_id: nextBranchId, ...nextSelection };
      });
      setError("");
      return;
    }
    setClassDraft((current) => ({
      ...current,
      [field]: field === "capacity" || field === "duration_minutes" || field === "price"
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
      onSelectSearchClass={(gymClass) => {
        navigateToPage("classes");
        openClassDetails(gymClass);
      }}
      onSelectSearchTrainer={(trainerId) => {
        setTrainerOpenRequest({ id: trainerId, sequence: ++searchResultSequenceRef.current });
        navigateToPage("trainers");
      }}
      onSelectSearchBranch={(branchId) => {
        setBranchFocusId(branchId);
        navigateToPage("branches");
      }}
    >
          {authBootstrapError && token && !user && !loading && (
            <div className="message message-error" role="alert">
              <span aria-hidden="true">!</span>{authBootstrapError}
              <button className="text-button" type="button" onClick={() => {
                setLoading(true);
                setAuthBootstrapRetry((attempt) => attempt + 1);
              }}>{t.retry}</button>
            </div>
          )}

          {page === "dashboard" && user?.role === "trainer" && token && (
            <TrainerDashboardPage token={token} language={language} t={t} />
          )}

          {page === "dashboard" && user?.role !== "trainer" && (
          <DashboardPage
            user={user}
            token={token}
            bookings={bookings}
            upcomingBookings={upcomingBookings}
            bookingsLoading={bookingsLoading}
            upcomingCount={upcomingBookings.length}
            memberships={memberMemberships}
            paymentHistory={paymentHistory}
            paymentHistoryLoading={paymentHistoryLoading}
            classes={classes}
            classesLoading={classesLoading}
            classesError={classesLoadError}
            onRetryClasses={() => void loadClasses("", true)}
            trainers={trainers}
            trainersLoading={trainersLoading}
            trainersError={trainerError}
            onRetryTrainers={() => void loadTrainers()}
            branches={branches}
            branchesLoading={branchesLoading}
            branchesError={branchesError}
            onRetryBranches={() => void loadBranches()}
            language={language}
            t={t}
            busy={busy}
            authMode={authMode}
            authName={authName}
            authEmail={authEmail}
            authPassword={authPassword}
            authDateOfBirth={authDateOfBirth}
            authPhone={authPhone}
            authGender={authGender}
            authTermsAccepted={authTermsAccepted}
            authPrivacyAccepted={authPrivacyAccepted}
            authMarketingOptIn={authMarketingOptIn}
            authError={authError}
            onAuthModeChange={setAuthMode}
            onAuthNameChange={setAuthName}
            onAuthEmailChange={setAuthEmail}
            onAuthPasswordChange={setAuthPassword}
            onAuthDateOfBirthChange={setAuthDateOfBirth}
            onAuthPhoneChange={setAuthPhone}
            onAuthGenderChange={setAuthGender}
            onAuthTermsAcceptedChange={setAuthTermsAccepted}
            onAuthPrivacyAcceptedChange={setAuthPrivacyAccepted}
            onAuthMarketingOptInChange={setAuthMarketingOptIn}
            onAuthErrorClear={() => setAuthError("")}
            onSubmitAuth={(event) => void submitAuth(event)}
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
            branches={branches}
            branchFilter={classBranchFilter}
            onBranchFilterChange={setClassBranchFilter}
            trainersLoading={trainersLoading}
            dateFilter={classDateFilter}
            trainerFilter={classTrainerFilter}
            classTypes={classTypes}
            typeFilter={classTypeFilter}
            difficulties={classDifficulties}
            difficultyFilter={classDifficultyFilter}
            sortOrder={classSortOrder}
            loading={classesLoading}
            busy={busy}
            loggedIn={Boolean(user)}
            manager={false}
            managementMode={false}
            bookedClassIds={bookedClassIds}
            error={classesLoadError || error}
            notice={notice}
            onSearchChange={setSearch}
            onDateFilterChange={setClassDateFilter}
            onTrainerFilterChange={setClassTrainerFilter}
            onTypeFilterChange={setClassTypeFilter}
            onDifficultyFilterChange={setClassDifficultyFilter}
            onSortChange={setClassSortOrder}
            onClearFilters={() => {
              setSearch("");
              setClassDateFilter("");
              setClassTrainerFilter("");
              setClassTypeFilter("");
              setClassDifficultyFilter("");
              setClassBranchFilter("");
              setClassSortOrder("asc");
            }}
            onClearError={() => { setError(""); setClassesLoadError(""); }}
            onRetry={() => void loadClasses(search, true)}
            onClearNotice={() => setNotice("")}
            onViewDetails={(gymClass) => void openClassDetails(gymClass)}
            onEdit={editClass}
            onDelete={(classId) => void removeClass(classId)}
          />
        )}

        {page === "bookings" && user && (
          <MemberBookingsPage
            token={token}
            bookings={bookings}
            historyBookings={bookingHistory}
            historyError={bookingHistoryError}
            historyLoading={bookingHistoryLoading}
            loading={bookingsLoading}
            onRetry={() => { void loadBookings(token); void loadBookingHistory(token); }}
            busy={busy}
            language={language}
            t={t}
            error={dashboardError}
            notice={dashboardNotice}
            onClearError={() => setDashboardError("")}
            onClearNotice={() => setDashboardNotice("")}
            onBrowseClasses={() => navigateToPage("classes")}
            onCancel={(booking) => {
              if (window.confirm(t.cancelBookingConfirm)) void toggleBooking(booking.gym_class, "dashboard");
            }}
          />
        )}

        {page === "attendance" && isManager && token && (
          <TrainerDashboardPage
            token={token}
            language={language}
            t={t}
            readOnly={user ? !canManageAttendanceForRole(user.role) : true}
            allowManualCorrections={user?.role === "admin"}
            title={t.staffAttendanceTitle}
            intro={t.staffAttendanceIntro}
          />
        )}

        {page === "checkout" && user?.role === "member" && (
          <CheckoutPage
            gymClass={checkoutClass}
            user={user}
            token={token}
            language={language}
            t={t}
            loading={checkoutLoading}
            busy={busy}
            error={checkoutError}
            notice={checkoutNotice}
            onBack={backToCheckoutClass}
            onPay={startClassCheckout}
            onSignIn={() => { setAuthMode("login"); navigateToPage("dashboard", "account-card"); }}
            onManagePaymentMethods={() => navigateToPage("profile")}
          />
        )}

        <NotificationToast token={user ? token : ""} userId={user?.id ?? 0} language={language} page={page} unread={unreadNotifications} onOpen={() => navigateToPage("notifications")} />

        {user?.role === "member" && token && <SupportChat token={token} userId={user.id} language={language} classes={classes} bookings={bookings} />}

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
            loading={paymentsLoading}
            paymentsError={paymentsError}
            onRetry={() => void loadMemberPayments(token)}
            onRetryHistory={() => void loadPaymentHistory(token)}
            busy={busy}
            notice={paymentNotice}
            onCheckoutStarted={async (message) => {
              setPaymentNotice(message);
              await Promise.all([refresh(), loadMemberPayments(token)]);
            }}
            onManagePaymentMethods={() => navigateToPage("profile")}
          />
        )}

        {page === "support" && user && token && (user.role === "member" || isAdmin) && (
          <FeedbackPage token={token} language={language} t={t} manager={isAdmin} />
        )}

        {page === "guestPass" && user && token && (
          <GuestPassPage token={token} role={user.role} language={language} t={t} />
        )}

        {page === "reviews" && user?.role === "member" && token && (
          <ReviewsPage token={token} language={language} t={t} onSaved={() => { void loadClasses("", true); void loadTrainers(); }} />
        )}

        {page === "branches" && <BranchesPage
          token={token}
          manager={isManager}
          language={language}
          t={t}
          classes={classes}
          classesLoading={classesLoading}
          focusBranchId={branchFocusId}
          onBranchFocusHandled={() => setBranchFocusId(null)}
          onViewClasses={(branchId) => {
            setClassBranchFilter(String(branchId));
            setClassDateFilter("");
            setClassTrainerFilter("");
            setClassTypeFilter("");
            setClassDifficultyFilter("");
            setClassSortOrder("asc");
            navigateToPage(isManager ? "manageClasses" : "classes");
          }}
        />}
        {page === "trainers" && !isManager && (
          <TrainersPage
            trainers={trainers}
            classes={classes}
            classesLoading={classesLoading}
            branches={branches}
            loading={trainersLoading}
            error={trainerError}
            language={language}
            t={t}
            openTrainerRequest={trainerOpenRequest}
            onTrainerRequestHandled={() => setTrainerOpenRequest(null)}
            onViewClass={(gymClass) => { navigateToPage("classes"); openClassDetails(gymClass); }}
            onRetry={() => void loadTrainers()}
            onBrowseTrainerClasses={(trainerId) => {
              setClassTrainerFilter(String(trainerId));
              setClassDateFilter("");
              setClassTypeFilter("");
              setClassDifficultyFilter("");
              setClassBranchFilter("");
              setClassSortOrder("asc");
              navigateToPage("classes");
            }}
          />
        )}
        {page === "memberships" && user && <MembershipsPage token={token} user={user} manager={isManager} language={language} t={t} onManagePaymentMethods={() => navigateToPage("profile")} onBrowseClasses={() => navigateToPage("classes")} onPurchaseCompleted={async () => { if (token) await Promise.all([loadBookings(token), loadBookingHistory(token), loadPaymentHistory(token)]); }} />}
        {page === "recovery" && <PasswordRecoveryPage language={language} t={t} onComplete={() => { setAuthMode("login"); navigateToPage("dashboard", "account-card"); }} />}

        {page === "profile" && user && (
          <section className="profile-page" aria-labelledby="profile-title">
            <div className="profile-page-heading">
              <div className="section-kicker">{t.myAccount}</div>
              <h1 id="profile-title">{t.myAccount}<span className="heading-period">.</span></h1>
              <p>{t.profileIntro}</p>
            </div>
            <div className="profile-page-card">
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
                  {user.role === "member" && <>
                    <label htmlFor="profile-dob">{t.dateOfBirth}<input id="profile-dob" type="date" max={almatyDateKey(new Date())} value={profileDraft.date_of_birth} onChange={(event) => setProfileDraft((current) => ({ ...current, date_of_birth: event.target.value }))} disabled={profileBusy} /></label>
                    <label htmlFor="profile-phone">{t.phoneNumber}<input id="profile-phone" type="tel" maxLength={30} value={profileDraft.phone_number} onChange={(event) => setProfileDraft((current) => ({ ...current, phone_number: event.target.value }))} disabled={profileBusy} /></label>
                    <label htmlFor="profile-gender">{t.gender}<select id="profile-gender" value={profileDraft.gender} onChange={(event) => setProfileDraft((current) => ({ ...current, gender: event.target.value }))} disabled={profileBusy}><option value="">{t.genderOptional}</option><option value="female">{t.genderFemale}</option><option value="male">{t.genderMale}</option><option value="other">{t.genderOther}</option></select></label>
                  </>}
                  <div className="profile-role-field">
                    <span>{t.accountRole}</span>
                    <strong>{roleLabel(user.role, t)}</strong>
                  </div>
                  <div className="profile-form-actions">
                    <button className="submit-button" type="submit" disabled={profileBusy}>
                      {profileBusy ? t.saving : t.saveProfile}<ActionIcon name="open" />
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
                    {user.date_of_birth && <div><dt>{t.dateOfBirth}</dt><dd>{user.date_of_birth}{user.age != null ? ` · ${user.age}` : ""}</dd></div>}
                    {user.phone_number && <div><dt>{t.phoneNumber}</dt><dd>{user.phone_number}</dd></div>}
                    {user.gender && <div><dt>{t.gender}</dt><dd>{user.gender}</dd></div>}
                    <div>
                      <dt>{t.accountRole}</dt>
                      <dd>{roleLabel(user.role, t)}</dd>
                    </div>
                  </dl>
                  {user.username && user.role !== "member" ? (
                    <p className="profile-edit-unavailable" role="note">{t.profileEditUnavailable}</p>
                  ) : (
                    <button className="outline-button profile-edit-button" type="button" onClick={beginProfileEdit}>
                      {t.editProfile}<ActionIcon name="open" />
                    </button>
                  )}
                </>
              )}
              {profileError && <div className="message message-error profile-message" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{profileError}<button type="button" onClick={() => setProfileError("")} aria-label={t.dismissMessage}>×</button></div>}
              {profileNotice && <div className="message message-success profile-message" role="status" aria-live="polite" aria-atomic="true"><ActionIcon name="check" />{profileNotice}<button type="button" onClick={() => setProfileNotice("")} aria-label={t.dismissMessage}>×</button></div>}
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
                <button className="submit-button" type="submit" disabled={securityBusy}>{securityBusy ? t.saving : t.changePassword}<ActionIcon name="open" /></button>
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
            {user.role === "member" && <MembershipSummary token={token} language={language} t={t} />}
            {user.role === "member" && <PaymentMethodsSection token={token} language={language} t={t} />}
            <SecurityQuestionSection token={token} language={language} t={t} />
          </section>
        )}

        {(page === "bookings" || page === "profile" || page === "trainers" || page === "manageClasses" || page === "users" || page === "adminBookings" || page === "payments" || page === "adminPayments" || page === "support" || page === "memberships") && !user && loading && (
          <div className="protected-page-loading" role="status" aria-live="polite">{t.loading}</div>
        )}

        {page === "trainers" && user && isManager && (
          <section className="trainer-management-page" aria-labelledby="trainer-page-title">
            <div className="trainer-page-heading">
              <div className="section-kicker">{t.manage}</div>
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
            {trainerNotice && <div className="message message-success trainer-message" role="status" aria-live="polite" aria-atomic="true"><ActionIcon name="check" />{trainerNotice}<button type="button" onClick={() => setTrainerNotice("")} aria-label={t.dismissMessage}>×</button></div>}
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
                  <button className="submit-button compact" type="submit" disabled={trainerBusy}>{trainerBusy ? t.saving : t.saveClass}<ActionIcon name="open" /></button>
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
                  <article className="trainer-row" id={`managed-trainer-${trainer.id}`} tabIndex={-1} key={trainer.id}>
                    <div className="trainer-initial" aria-hidden="true">{trainer.full_name.slice(0, 1).toUpperCase()}</div>
                    <div className="trainer-main">
                      <h2>{trainer.full_name}</h2>
                      <span>{trainer.specialization} · {trainer.experience} {t.experienceYears.toLowerCase()}</span>
                      <p>{trainer.description?.trim() || t.noTrainerDescription}</p>
                      <TrainerBranchesControl trainerId={trainer.id} branches={branches} token={token} t={t} />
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
                <div className="section-kicker">{t.manage}</div>
                <h2>{t.classEditor}<span className="heading-period">.</span></h2>
              </div>
              {!showClassForm && <button className="outline-button" onClick={startNewClass}>+ {t.newClass}</button>}
            </div>
            {error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{error}<button type="button" onClick={() => setError("")} aria-label={t.dismissMessage}>×</button></div>}
            {notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><ActionIcon name="check" />{notice}<button type="button" onClick={() => setNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            <p className="management-copy">{t.roleHelp}</p>
            {showClassForm && (
              <form className="editor-form" onSubmit={(event) => void saveClass(event)}>
                <div className="editor-title-row">
                  <h3>{editingClassId ? t.editClass : t.newClass}</h3>
                  <button type="button" className="close-button" aria-label={t.close} onClick={() => { setShowClassForm(false); setEditingClassId(null); }}>×</button>
                </div>
                <div className="editor-grid">
                  <label>{t.className}<input required minLength={2} maxLength={100} value={classDraft.title} onChange={(event) => updateClassDraft("title", event.target.value)} /></label>
                  <label>{t.branch}<select required value={classDraft.branch_id ?? ""} onChange={(event) => updateClassDraft("branch_id", event.target.value)} disabled={branchesLoading || branches.length === 0}><option value="">{branchesLoading ? t.loading : t.selectBranch}</option>{branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={branch.id}>{branch.branch_name}</option>)}</select></label>
                  <label>{t.classTypeAdmin}<input maxLength={100} value={classDraft.class_type} onChange={(event) => updateClassDraft("class_type", event.target.value)} /></label>
                  <label>{t.classDifficulty}<input maxLength={80} value={classDraft.difficulty_level} onChange={(event) => updateClassDraft("difficulty_level", event.target.value)} /></label>
                  <label>{t.trainer}
                    <select
                      required
                      value={classDraftTrainerId !== null ? String(classDraftTrainerId) : ""}
                      onChange={(event) => selectClassTrainer(event.target.value)}
                      aria-label={t.trainer}
                      disabled={trainersLoading || classDraft.branch_id === null || trainerBranchAssignmentsStatus !== "loaded" || classDraftBranchTrainers.length === 0}
                    >
                      <option value="" disabled>
                        {classDraft.branch_id === null
                          ? t.chooseBranchBeforeTrainer
                          : trainersLoading || trainerBranchAssignmentsStatus === "idle" || trainerBranchAssignmentsStatus === "loading"
                            ? t.trainerLoading
                            : t.selectTrainer}
                      </option>
                      {classDraftBranchTrainers.map((trainer) => <option value={String(trainer.id)} key={trainer.id}>{trainer.full_name}</option>)}
                    </select>
                    {classDraft.branch_id === null && (
                      <span className="trainer-select-help" role="status">{t.chooseBranchBeforeTrainer}</span>
                    )}
                    {classDraft.branch_id !== null && (trainerBranchAssignmentsStatus === "idle" || trainerBranchAssignmentsStatus === "loading" || trainersLoading) && (
                      <span className="trainer-select-help" role="status" aria-live="polite">{t.trainerLoading}</span>
                    )}
                    {classDraft.branch_id !== null && trainerBranchAssignmentsStatus === "error" && (
                      <span className="trainer-select-help" role="alert">
                        {trainerBranchAssignmentsError || t.trainerBranchAssignmentsLoadFailed}{" "}
                        <button type="button" className="text-button" onClick={() => setTrainerBranchAssignmentsReload((current) => current + 1)}>{t.retry}</button>
                      </span>
                    )}
                    {classDraft.branch_id !== null && trainerBranchAssignmentsStatus === "loaded" && trainers.length === 0 && (
                      <span className="trainer-select-help">{t.noTrainersAvailable} <a href={appPagePath.trainers} onClick={(event) => handlePageLink(event, "trainers")}>{t.manageTrainers}</a></span>
                    )}
                    {classDraft.branch_id !== null && trainerBranchAssignmentsStatus === "loaded" && trainers.length > 0 && classDraftBranchTrainers.length === 0 && (
                      <span className="trainer-select-help" role="status">{t.noTrainersAssignedToBranch} <a href={appPagePath.trainers} onClick={(event) => handlePageLink(event, "trainers")}>{t.manageTrainers}</a></span>
                    )}
                  </label>
                  <label className="span-two">{t.description}<textarea maxLength={1000} rows={2} value={classDraft.description} onChange={(event) => updateClassDraft("description", event.target.value)} /></label>
                  <label>{t.exactLocation}<input maxLength={200} value={classDraft.exact_location} onChange={(event) => updateClassDraft("exact_location", event.target.value)} /></label>
                  <label>{t.whatToBring}<input maxLength={1000} value={classDraft.what_to_bring} onChange={(event) => updateClassDraft("what_to_bring", event.target.value)} /></label>
                  <label className="span-two">{t.classRules}<textarea maxLength={2000} rows={2} value={classDraft.class_rules} onChange={(event) => updateClassDraft("class_rules", event.target.value)} /></label>
                  <label className="span-two">{t.cancellationPolicy}<textarea maxLength={2000} rows={2} value={classDraft.cancellation_policy} onChange={(event) => updateClassDraft("cancellation_policy", event.target.value)} /></label>
                  <label>{t.startTime}<input required type="datetime-local" value={classDraft.starts_at} onChange={(event) => updateClassDraft("starts_at", event.target.value)} /></label>
                  <label>{t.room}<input maxLength={120} value={classDraft.location} onChange={(event) => updateClassDraft("location", event.target.value)} /></label>
                  <label>{t.duration}<input required type="number" min={15} max={300} value={classDraft.duration_minutes} onChange={(event) => updateClassDraft("duration_minutes", event.target.value)} /></label>
                  <label>{t.capacity}<input required type="number" min={1} max={30} value={classDraft.capacity} onChange={(event) => updateClassDraft("capacity", event.target.value)} /></label>
                  <label>{t.price}<input required type="number" min={0} step="0.01" value={classDraft.price} onChange={(event) => updateClassDraft("price", event.target.value)} /></label>
                </div>
                <div className="editor-actions">
                  <button className="submit-button compact" type="submit" disabled={busy}>{editingClassId ? t.saveClass : t.addClass}<ActionIcon name="open" /></button>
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
            branches={branches}
            branchFilter={classBranchFilter}
            onBranchFilterChange={setClassBranchFilter}
            trainersLoading={trainersLoading}
            dateFilter={classDateFilter}
            trainerFilter={classTrainerFilter}
            classTypes={classTypes}
            typeFilter={classTypeFilter}
            difficulties={classDifficulties}
            difficultyFilter={classDifficultyFilter}
            sortOrder={classSortOrder}
            loading={classesLoading}
            busy={busy}
            loggedIn={Boolean(user)}
            manager={true}
            managementMode={true}
            bookedClassIds={bookedClassIds}
            error={classesLoadError}
            notice=""
            onSearchChange={setSearch}
            onDateFilterChange={setClassDateFilter}
            onTrainerFilterChange={setClassTrainerFilter}
            onTypeFilterChange={setClassTypeFilter}
            onDifficultyFilterChange={setClassDifficultyFilter}
            onSortChange={setClassSortOrder}
            onClearFilters={() => {
              setSearch("");
              setClassDateFilter("");
              setClassTrainerFilter("");
              setClassTypeFilter("");
              setClassDifficultyFilter("");
              setClassBranchFilter("");
              setClassSortOrder("asc");
            }}
            onClearError={() => { setError(""); setClassesLoadError(""); }}
            onRetry={() => void loadClasses(search, true)}
            onClearNotice={() => setNotice("")}
            onViewDetails={(gymClass) => void openClassDetails(gymClass)}
            onEdit={editClass}
            onDelete={(classId) => void removeClass(classId)}
          />
          </>
        )}

        {page === "adminBookings" && isAdmin && token && <AdminOverview token={token} language={language} view="bookings" />}
        {page === "adminPayments" && isAdmin && token && <PaymentStatsDashboard token={token} language={language} />}
        {page === "adminPayments" && isAdmin && token && <AdminPayments token={token} language={language} />}

        {page === "users" && isAdmin && (
          <section className="management-section people-section">
            <div className="management-heading">
              <div>
                <div className="section-kicker">{t.roleAdmin}</div>
                <h2>{t.users}<span className="heading-period">.</span></h2>
              </div>
            </div>
            {error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{error}<button type="button" onClick={() => setError("")} aria-label={t.dismissMessage}>×</button></div>}
            {notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><ActionIcon name="check" />{notice}<button type="button" onClick={() => setNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            <form className="person-create-form" onSubmit={(event) => void createPerson(event)}>
              <div className="person-form-title"><span className="small-plus">+</span><strong>{t.addPerson}</strong></div>
              <div className="person-create-grid">
                <label>{t.fullName}<input required minLength={2} maxLength={100} value={personDraft.name} onChange={(event) => setPersonDraft({ ...personDraft, name: event.target.value })} /></label>
                <label>{t.email}<input required type="email" maxLength={150} value={personDraft.email} onChange={(event) => setPersonDraft({ ...personDraft, email: event.target.value })} /></label>
                <label>{t.tempPassword}<input required type="password" minLength={10} maxLength={128} value={personDraft.password} onChange={(event) => setPersonDraft({ ...personDraft, password: event.target.value })} /></label>
                <label>{t.roleField}
                  <select value={personDraft.role} onChange={(event) => setPersonDraft({ ...personDraft, role: event.target.value as Role, trainer_id: null })}>
                    <option value="member">{t.roleMember}</option>
                    <option value="trainer">{t.roleTrainer}</option>
                    <option value="staff">{t.roleStaff}</option>
                    <option value="admin">{t.roleAdmin}</option>
                  </select>
                </label>
                {personDraft.role === "trainer" && <label className="person-trainer-field">{t.selectTrainerAccount}
                  <select required value={personDraft.trainer_id ?? ""} onChange={(event) => {
                    const selectedId = event.target.value ? Number(event.target.value) : null;
                    const selectedTrainer = trainers.find((item) => item.id === selectedId);
                    setPersonDraft({
                      ...personDraft,
                      trainer_id: selectedId,
                      name: selectedTrainer?.full_name ?? personDraft.name,
                      email: selectedTrainer?.email ?? personDraft.email,
                    });
                  }}>
                    <option value="">{t.selectTrainerAccount}</option>
                    {trainers.map((item) => <option key={item.id} value={item.id}>{item.full_name} · {item.email ?? ""}</option>)}
                  </select>
                </label>}
              </div>
              <button className="outline-button" type="submit" disabled={busy || (personDraft.role === "trainer" && personDraft.trainer_id === null)}>{t.createPerson}<ActionIcon name="open" /></button>
            </form>
            <label className="people-search"><span>⌕</span><input value={peopleSearch} onChange={(event) => setPeopleSearch(event.target.value)} placeholder={t.searchMembers} /></label>
            {users.length === 0 ? <div className="people-empty">{t.noMembers}</div> : (
              <div className="people-list">
                {users.map((person) => (
                  <div className="person-row" key={person.id}>
                    <div className="person-initial">{person.name.slice(0, 1).toUpperCase()}</div>
                    <div className="person-main"><strong>{person.name}</strong><span>{person.email || t.notAvailable}{person.username ? ` · ${t.username}: ${person.username}` : ""} · {person.is_active === false ? t.personInactive : t.personActive}</span></div>
                    <div className="person-controls">
                      <select aria-label={t.members + ": " + person.name} value={person.role} onChange={(event) => void changeRole(person, event.target.value as Role)}>
                        <option value="member">{t.roleMember}</option>
                        <option value="trainer">{t.roleTrainer}</option>
                        <option value="staff">{t.roleStaff}</option>
                        <option value="admin">{t.roleAdmin}</option>
                      </select>
                      {(person.role === "trainer" || Object.hasOwn(trainerRoleDrafts, person.id)) && <div className="person-trainer-link">
                        <select aria-label={`${t.selectTrainerAccount}: ${person.name}`} value={trainerRoleDrafts[person.id] ?? person.trainer_id ?? ""} onChange={(event) => setTrainerRoleDrafts((current) => ({ ...current, [person.id]: event.target.value ? Number(event.target.value) : "" }))}>
                          <option value="">{t.selectTrainerAccount}</option>
                          {trainers.map((item) => <option key={item.id} value={item.id}>{item.full_name} · {item.email ?? ""}</option>)}
                        </select>
                        <button className="person-status-toggle" type="button" disabled={typeof trainerRoleDrafts[person.id] !== "number" || busy} onClick={() => void saveTrainerRole(person)}>{t.saveTrainerAccess}</button>
                        {Object.hasOwn(trainerRoleDrafts, person.id) && <button className="text-button" type="button" onClick={() => setTrainerRoleDrafts((current) => { const next = { ...current }; delete next[person.id]; return next; })}>{t.cancel}</button>}
                      </div>}
                      <button className="person-status-toggle" type="button" disabled={person.id === user?.id} onClick={() => void togglePersonStatus(person)}>
                        {person.is_active === false ? t.activatePerson : t.deactivatePerson}
                      </button>
                    </div>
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
          memberships={memberMemberships}
          booked={bookedClassIds.has(selectedClass.id)}
          busy={busy}
          loading={classDetailsLoading}
          error={classDetailsError}
          onRetry={() => void openClassDetailsById(selectedClass.id, selectedClass)}
          token={token}
          onClose={() => setSelectedClass(null)}
          onBook={(gymClass, membershipId, guestPassCode) => {
            void handleClassAction(gymClass, membershipId, guestPassCode).then((success) => {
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
  "Couldn't reach the server. Check that it is running and try again.": "networkError",
  "The server connection is not configured. Please try again later.": "networkError",
  "The request timed out. Please try again.": "errorRequestTimeout",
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
  "You already have a booking for this class.": "guestPassAlreadyBooked",
  "This class is full.": "errorClassFull",
  "An active membership is required to create a guest pass.": "guestPassActiveMembershipRequired",
  "You cannot redeem your own guest pass.": "guestPassSelfRedeem",
  "This guest pass is invalid.": "guestPassInvalid",
  "This guest pass has already been used.": "guestPassAlreadyUsed",
  "This guest pass has expired.": "guestPassExpired",
  "A cancelled guest-pass booking cannot be reused for another free booking.": "guestPassAlreadyUsed",
  "Select a saved Demo payment method.": "noSavedDemoMethods",
  "This saved demo payment method could not be found.": "errorPaymentMethodNotFound",
  "This saved demo payment method is not supported.": "errorPaymentMethodUnsupported",
  "This booking already has a successful payment.": "errorBookingAlreadyPaid",
  "This booking is already paid.": "errorBookingAlreadyPaid",
  "Only an active booking can be paid.": "errorOnlyActiveBooking",
  "This class does not require individual payment.": "errorPaymentNotNeeded",
  "This class is free. No payment is needed.": "errorPaymentNotNeeded",
  "This promo code is invalid or unavailable.": "errorPromoInvalid",
  "Promo codes are temporarily unavailable.": "errorPromoUnavailable",
  "Apply the promo code again before paying.": "errorPromoReapply",
  "Cancel the old pending checkout before starting a demo payment.": "errorPendingPaymentCancel",
  "You already have a pending or active membership for this access scope.": "errorMembershipAlreadyActive",
  "You already have a pending or active membership.": "errorMembershipAlreadyActive",
  "Select an active branch for this membership.": "errorSelectActiveBranch",
  "Use secure checkout before booking this paid class.": "errorSecureCheckoutRequired",
  "There is no active booking to cancel.": "errorNoActiveBooking",
  "Bookings can only be cancelled before the class starts.": "cancellationUnavailableAfterStart",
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
  "You cannot deactivate your own account.": "errorOwnAccountDeactivate",
  "At least one active admin account must remain.": "errorLastAdmin",
  "This feedback could not be found.": "errorFeedbackNotFound",
  "This completed booking could not be found.": "errorBookingNotFound",
  "You cannot edit another member's review.": "errorNoPermission",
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
  return role === "admin" ? t.roleAdmin : role === "staff" ? t.roleStaff : role === "trainer" ? t.roleTrainer : t.roleMember;
}

export default App;
