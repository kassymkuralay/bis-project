import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, MouseEvent } from "react";
import { api, ApiError } from "./api";
import AdminOverview from "./AdminOverview";
import AdminPayments from "./AdminPayments";
import PaymentBox from "./PaymentBox";
import { messages } from "./i18n";
import type {
  AuthResult,
  Booking,
  ClassDraft,
  GymClass,
  Language,
  MyBookingPayment,
  Role,
  Trainer,
  TrainerDraft,
  User,
} from "./types";

type AuthMode = "login" | "register";
type AppPage = "home" | "bookings" | "profile" | "trainers";
type PersonDraft = { name: string; email: string; password: string; role: Role };

const TOKEN_KEY = "gym-booking-token";
const LANGUAGE_KEY = "gym-booking-language";
const appPagePath: Record<AppPage, string> = {
  home: "/",
  bookings: "/bookings",
  profile: "/profile",
  trainers: "/trainers",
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

function getDateLocale(language: Language): string {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

function pageFromPath(pathname: string): AppPage {
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  if (normalizedPath === "/bookings") return "bookings";
  if (normalizedPath === "/profile") return "profile";
  if (normalizedPath === "/trainers") return "trainers";
  return "home";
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
  const [page, setPage] = useState<AppPage>(() => pageFromPath(window.location.pathname));
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) ?? "");
  const [user, setUser] = useState<User | null>(null);
  const [classes, setClasses] = useState<GymClass[]>([]);
  const [trainers, setTrainers] = useState<Trainer[]>([]);
  const [trainersLoading, setTrainersLoading] = useState(false);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [bookingsLoading, setBookingsLoading] = useState(false);
  const [payments, setPayments] = useState<MyBookingPayment[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [search, setSearch] = useState("");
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
  const [authError, setAuthError] = useState("");
  const [notice, setNotice] = useState("");
  const [dashboardError, setDashboardError] = useState("");
  const [dashboardNotice, setDashboardNotice] = useState("");
  const [profileDraft, setProfileDraft] = useState({ name: "", email: "" });
  const [profileEditing, setProfileEditing] = useState(false);
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profileNotice, setProfileNotice] = useState("");
  const [trainerDraft, setTrainerDraft] = useState<TrainerDraft>({
    full_name: "",
    specialization: "",
    experience: 0,
    description: "",
  });
  const [editingTrainerId, setEditingTrainerId] = useState<number | null>(null);
  const [showTrainerForm, setShowTrainerForm] = useState(false);
  const [trainerBusy, setTrainerBusy] = useState(false);
  const [trainerError, setTrainerError] = useState("");
  const [trainerNotice, setTrainerNotice] = useState("");

  const t = messages[language];
  const isManager = user?.role === "staff" || user?.role === "admin";
  const isAdmin = user?.role === "admin";

  function navigateToPage(nextPage: AppPage, scrollTarget?: string) {
    const nextPath = appPagePath[nextPage];
    if (window.location.pathname !== nextPath || window.location.hash) {
      window.history.pushState({}, "", nextPath);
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
    if (nextPage !== "home" && !user) {
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("home", "account-card");
      return;
    }
    navigateToPage(nextPage);
  }

  function handleSectionLink(event: MouseEvent<HTMLAnchorElement>, sectionId: string) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigateToPage("home", sectionId);
  }
  const bookedClassIds = useMemo(
    () => new Set(bookings.map((booking) => booking.gym_class.id)),
    [bookings],
  );
  const paymentByBooking = useMemo(
    () => new Map(payments.map((payment) => [payment.booking_id, payment])),
    [payments],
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
  const visibleClasses = classes;

  const loadClasses = useCallback(async (phrase: string) => {
    try {
      setClasses(await api.classes(phrase));
    } catch (reason) {
      setError(errorMessage(reason, languageRef.current));
    }
  }, []);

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
    try {
      // Bookings and their payment state are loaded together, so after every
      // book / cancel / pay the "My Bookings" page shows the real status.
      const [items, paymentItems] = await Promise.all([
        api.bookings(activeToken),
        api.myPayments(activeToken).catch(() => [] as MyBookingPayment[]),
      ]);
      setBookings(items);
      setPayments(paymentItems);
    } catch (reason) {
      setError(errorMessage(reason, languageRef.current));
    } finally {
      setBookingsLoading(false);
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
    setProfileError((current) => localizeStoredMessage(current, previousLanguage, language));
    setProfileNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerError((current) => localizeStoredMessage(current, previousLanguage, language));
    setTrainerNotice((current) => localizeStoredMessage(current, previousLanguage, language));
    previousLanguageRef.current = language;
  }, [language]);

  useEffect(() => {
    localStorage.setItem(LANGUAGE_KEY, language);
    document.documentElement.lang = language === "kk" ? "kk-KZ" : language;
    document.title =
      page === "bookings"
        ? t.bookingsPageTitle
        : page === "profile"
          ? t.profilePageTitle
          : page === "trainers"
            ? t.trainersPageTitle
            : t.pageTitle;
    document
      .querySelector<HTMLMetaElement>('meta[name="description"]')
      ?.setAttribute("content", t.pageDescription);
  }, [language, page, t.bookingsPageTitle, t.pageDescription, t.pageTitle, t.profilePageTitle, t.trainersPageTitle]);

  useEffect(() => {
    function syncPageFromLocation() {
      setPage(pageFromPath(window.location.pathname));
    }
    window.addEventListener("popstate", syncPageFromLocation);
    return () => window.removeEventListener("popstate", syncPageFromLocation);
  }, []);

  useEffect(() => {
    if ((page === "bookings" || page === "profile" || page === "trainers") && !loading && !user) {
      setAuthMode("login");
      setAuthError(t.loginRequired);
      navigateToPage("home", "account-card");
    }
  }, [loading, page, t.loginRequired, user]);

  useEffect(() => {
    if (page === "trainers" && !loading && user && !isManager) {
      setError(t.errorNoPermission);
      navigateToPage("home");
    }
  }, [isManager, loading, page, t.errorNoPermission, user]);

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
    if (isManager) {
      void loadTrainers();
    } else {
      setTrainers([]);
    }
  }, [isManager, loadTrainers]);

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

  async function signOut() {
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
      setBusy(false);
      setNotice("");
      setDashboardError("");
      setDashboardNotice("");
      navigateToPage("home");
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

  async function toggleBooking(
    gymClass: GymClass,
    feedbackArea: "schedule" | "dashboard" = "schedule",
  ) {
    const showError = feedbackArea === "dashboard" ? setDashboardError : setError;
    const showNotice = feedbackArea === "dashboard" ? setDashboardNotice : setNotice;
    if (!token) {
      showError(t.signInToBook + ".");
      showNotice("");
      document.getElementById("account-card")?.scrollIntoView({ behavior: "smooth" });
      return;
    }
    const isCancellation = bookedClassIds.has(gymClass.id);
    setBusy(true);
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
    } catch (reason) {
      showNotice("");
      showError(errorMessage(reason, language));
      await loadClasses(search);
      await loadBookings(token);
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
    });
    setShowClassForm(true);
    document.getElementById("studio-tools")?.scrollIntoView({ behavior: "smooth" });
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
      const payload = { ...classDraft, starts_at: new Date(classDraft.starts_at).toISOString() };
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
    setTrainerDraft({ full_name: "", specialization: "", experience: 0, description: "" });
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
    };
    try {
      if (editingTrainerId !== null) {
        await api.updateTrainer(token, editingTrainerId, payload);
      } else {
        await api.createTrainer(token, payload);
      }
      setShowTrainerForm(false);
      setEditingTrainerId(null);
      setTrainerDraft({ full_name: "", specialization: "", experience: 0, description: "" });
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
        field === "capacity" || field === "duration_minutes"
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
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" onClick={(event) => handlePageLink(event, "home")} aria-label={t.brandHome}>
          <span className="brand-mark"><span /></span>
          <span>form <i>&amp;</i> field</span>
        </a>
        <nav className="topbar-actions" aria-label={t.pageActions}>
          <div className="primary-navigation">
            <a
              className={"nav-link" + (page === "home" ? " active" : "")}
              href="/"
              aria-current={page === "home" ? "page" : undefined}
              onClick={(event) => handlePageLink(event, "home")}
            >{t.home}</a>
            {isManager && (
              <a
                className="nav-link"
                href="/#studio-tools"
                onClick={(event) => handleSectionLink(event, "studio-tools")}
              >{t.classEditor}</a>
            )}
            <a
              className={"nav-link" + (page === "bookings" ? " active" : "")}
              href={appPagePath.bookings}
              aria-current={page === "bookings" ? "page" : undefined}
              onClick={(event) => handlePageLink(event, "bookings")}
            >{t.myBookings}</a>
            <a
              className={"nav-link" + (page === "profile" ? " active" : "")}
              href={appPagePath.profile}
              aria-current={page === "profile" ? "page" : undefined}
              onClick={(event) => handlePageLink(event, "profile")}
            >{t.myProfile}</a>
            {isManager && (
              <a
                className={"nav-link" + (page === "trainers" ? " active" : "")}
                href={appPagePath.trainers}
                aria-current={page === "trainers" ? "page" : undefined}
                onClick={(event) => handlePageLink(event, "trainers")}
              >{t.trainers}</a>
            )}
          </div>
          <div className="language-switch" aria-label={t.language}>
            <button
              className={language === "en" ? "selected" : ""}
              onClick={() => setLanguage("en")}
              aria-label={t.english}
              aria-pressed={language === "en"}
              type="button"
            >EN</button>
            <span />
            <button
              className={language === "ru" ? "selected" : ""}
              onClick={() => setLanguage("ru")}
              aria-label={t.russian}
              aria-pressed={language === "ru"}
              type="button"
            >RU</button>
            <span />
            <button
              className={language === "kk" ? "selected" : ""}
              onClick={() => setLanguage("kk")}
              aria-label={t.kazakh}
              aria-pressed={language === "kk"}
              type="button"
            >KZ</button>
          </div>
          {user ? (
            <div className="signed-in nav-account">
              <span className="avatar">{user.name.slice(0, 1).toUpperCase()}</span>
              <span className="signed-in-name">{user.name.split(" ")[0]}</span>
              <button className="text-button nav-logout" onClick={() => void signOut()} disabled={busy}>
                {t.logout}
              </button>
            </div>
          ) : (
            <a className="nav-cta nav-account" href="/#account-card" onClick={(event) => handleSectionLink(event, "account-card")}>{t.login}</a>
          )}
        </nav>
      </header>

      <main>
        {page === "home" && (
          <>
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-line" />{t.eyebrow}</div>
            <h1>
              {t.titleLine1}<br />
              {t.titleLine2} <em>{t.titleAccent}</em>
            </h1>
            <p className="hero-intro">{t.intro}</p>
            <a className="hero-link" href="#schedule">
              <span className="hero-link-icon">↓</span>
              {t.schedule}
            </a>
            <div className="hero-note">
              <span className="note-spark">✳</span>
              <span>01 / {t.heroNote}</span>
            </div>
          </div>
          <div className="hero-image" role="img" aria-label={t.heroImageAlt}>
            <div className="image-caption"><span className="caption-dot" /> {t.heroImageCaption}</div>
            <div className="hero-sticker">
              <span className="sticker-top">{t.stickerTop}</span>
              <span className="sticker-mark">↗</span>
              <span className="sticker-bottom">{t.stickerBottom}</span>
            </div>
          </div>
          <div className="hero-index">{t.heroIndex}</div>
        </section>

        <section className="booking-layout" id="schedule">
          <div className="schedule-column">
            <div className="section-heading">
              <div>
                <div className="section-kicker"><span>01</span> / {t.studio}</div>
                <h2>{t.schedule}<span className="heading-period">.</span></h2>
                <p>{t.scheduleNote}</p>
              </div>
              <div className="schedule-date">
                <span className="date-dot" />
                <span>{new Intl.DateTimeFormat(getDateLocale(language), { weekday: "long", month: "short", day: "numeric" }).format(new Date())}</span>
              </div>
            </div>

            <div className="schedule-controls">
              <label className="search-box">
                <span className="search-icon" aria-hidden="true">
                  <svg viewBox="0 0 20 20" fill="none"><circle cx="8.8" cy="8.8" r="5.9" /><path d="m13.2 13.2 4 4" /></svg>
                </span>
                <input
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder={t.searchPlaceholder}
                  aria-label={t.searchPlaceholder}
                />
                <span className="search-shortcut">⌕</span>
              </label>
              {user && (
                <div className="view-switch">
                  <button className="active" type="button" onClick={() => setSearch("")}>{t.allClasses}</button>
                  <button type="button" onClick={() => navigateToPage("bookings")}>
                    {t.myBookings}<span className="booking-count">{bookings.length}</span>
                  </button>
                </div>
              )}
            </div>

            {error && <div className="message message-error" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{error}<button onClick={() => setError("")} aria-label={t.dismissMessage}>×</button></div>}
            {notice && <div className="message message-success" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{notice}<button onClick={() => setNotice("")} aria-label={t.dismissMessage}>×</button></div>}

            {loading ? (
              <div className="empty-state"><span className="loading-dot" />{t.loading}</div>
            ) : visibleClasses.length === 0 ? (
              <div className="empty-state">
                <span className="empty-symbol">✳</span>
                <strong>{search ? t.noResults : t.noClasses}</strong>
                <span>{search ? "" : t.noClassesHint}</span>
              </div>
            ) : (
              <div className="class-list">
                {visibleClasses.map((gymClass, index) => (
                  <ClassCard
                    key={gymClass.id}
                    gymClass={gymClass}
                    language={language}
                    t={t}
                    booked={bookedClassIds.has(gymClass.id)}
                    loggedIn={Boolean(user)}
                    manager={Boolean(isManager)}
                    busy={busy}
                    index={index}
                    onBook={() => void toggleBooking(gymClass)}
                    onEdit={() => editClass(gymClass)}
                    onDelete={() => void removeClass(gymClass.id)}
                  />
                ))}
              </div>
            )}
            <div className="schedule-foot"><span className="foot-dash" /> {t.footer} <span className="foot-dash" /></div>
          </div>

          <aside className="side-column">
            <section className="account-card" id="account-card">
              <div className="card-topline"><span className="card-orbit">✳</span><span>{user ? t.welcome : t.accountPrompt}</span></div>
              {user ? (
                <div className="profile-block">
                  <div className="profile-avatar">{user.name.slice(0, 1).toUpperCase()}</div>
                  <h3>{user.name}</h3>
                  <p>{user.email}</p>
                  <span className={"role-tag role-" + user.role}>{roleLabel(user.role, t)}</span>
                  <div className="profile-rule" />
                  <div className="profile-stat"><span>{t.myBookings}</span><strong>{bookings.length.toString().padStart(2, "0")}</strong></div>
                  <a className="dashboard-jump" href={appPagePath.bookings} onClick={(event) => handlePageLink(event, "bookings")}>{t.openDashboard}<span>↓</span></a>
                  <button className="signout-button" onClick={() => void signOut()} disabled={busy}>{t.logout}<span>↗</span></button>
                </div>
              ) : (
                <>
                  <h3>{authMode === "login" ? t.welcome : t.join}<br /><em>{t.joinSubtitle}</em></h3>
                  <p className="account-subtext">{authMode === "login" ? t.accountPrompt : t.authRegisterPrompt}</p>
                  <div className="auth-tabs">
                    <button className={authMode === "login" ? "active" : ""} onClick={() => { setAuthMode("login"); setAuthError(""); setError(""); }}>{t.login}</button>
                    <button className={authMode === "register" ? "active" : ""} onClick={() => { setAuthMode("register"); setAuthError(""); setError(""); }}>{t.register}</button>
                  </div>
                  {authError && (
                    <div className="message message-error auth-message" role="alert" aria-atomic="true">
                      <span aria-hidden="true">!</span>
                      <span className="auth-message-text">{authError}</span>
                      <button onClick={() => setAuthError("")} aria-label={t.dismissMessage}>×</button>
                    </div>
                  )}
                  <form className="auth-form" onSubmit={(event) => void submitAuth(event)}>
                    {authMode === "register" && (
                      <label>{t.fullName}<input required minLength={2} maxLength={100} value={authName} onChange={(event) => setAuthName(event.target.value)} placeholder={t.yourName} autoComplete="name" /></label>
                    )}
                    <label>{t.email}<input required type="email" maxLength={254} value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} placeholder="you@example.com" autoComplete="email" /></label>
                    <label>{t.password}<input required minLength={authMode === "register" ? 10 : 1} maxLength={128} type="password" value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} autoComplete={authMode === "login" ? "current-password" : "new-password"} /></label>
                    {authMode === "register" && <span className="form-hint">{t.passwordHint}</span>}
                    <button className="submit-button" type="submit" disabled={busy}>
                      {busy ? "…" : authMode === "login" ? t.login : t.register}<span>↗</span>
                    </button>
                  </form>
                  <div className="secure-note"><span>⌑</span> {t.privateDetails}</div>
                </>
              )}
              <div className="card-corner">FF / 01</div>
            </section>

            <div className="quote-card">
              <span className="quote-mark">“</span>
              <blockquote>{t.quote}</blockquote>
              <div className="quote-credit"><span /> {t.quoteCredit}</div>
            </div>
          </aside>
        </section>
          </>
        )}

        {page === "bookings" && user && (
          <section className="member-dashboard" id="member-dashboard" aria-labelledby="dashboard-title">
            <div className="dashboard-heading">
              <div>
                <div className="section-kicker"><span>02</span> / {t.myBookings}</div>
                <h2 id="dashboard-title">{t.dashboardTitle}<span className="heading-period">.</span></h2>
                <p>{t.dashboardIntro}</p>
              </div>
              <a className="outline-button dashboard-schedule-link" href="/#schedule" onClick={(event) => handleSectionLink(event, "schedule")}>{t.browseClasses}<span>↗</span></a>
            </div>

            <div className="dashboard-stats">
              <article className="dashboard-stat">
                <span>{t.totalBookings}</span>
                <strong>{bookings.length}</strong>
                <small>{t.activeBookingsNote}</small>
              </article>
              <article className="dashboard-stat dashboard-stat-light">
                <span>{t.upcomingClasses}</span>
                <strong>{upcomingBookings.length}</strong>
                <small>{t.upcomingCountNote}</small>
              </article>
            </div>

            <div className="dashboard-list-heading">
              <div>
                <h3>{t.upcomingClasses}</h3>
                <p>{t.upcomingListNote}</p>
              </div>
              <span className="dashboard-list-count">{String(upcomingBookings.length).padStart(2, "0")}</span>
            </div>

            {dashboardError && (
              <div className="message message-error" role="alert" aria-atomic="true">
                <span aria-hidden="true">!</span>
                {dashboardError}
                <button onClick={() => setDashboardError("")} aria-label={t.dismissMessage}>×</button>
              </div>
            )}
            {dashboardNotice && (
              <div className="message message-success" role="status" aria-live="polite" aria-atomic="true">
                <span aria-hidden="true">✓</span>
                {dashboardNotice}
                <button onClick={() => setDashboardNotice("")} aria-label={t.dismissMessage}>×</button>
              </div>
            )}

            {bookingsLoading ? (
              <div className="dashboard-empty" role="status" aria-live="polite">{t.loading}</div>
            ) : upcomingBookings.length > 0 ? (
              <div className="dashboard-booking-list">
                {upcomingBookings.map((booking) => (
                  <DashboardBookingCard
                    key={booking.id}
                    booking={booking}
                    language={language}
                    t={t}
                    busy={busy}
                    token={token}
                    payment={paymentByBooking.get(booking.id)}
                    onPaid={(message) => {
                      setDashboardError("");
                      setDashboardNotice(message);
                      void loadBookings(token);
                    }}
                    onCancel={() => void toggleBooking(booking.gym_class, "dashboard")}
                  />
                ))}
              </div>
            ) : (
              <div className="dashboard-empty">
                <span className="empty-symbol" aria-hidden="true">✳</span>
                <strong>{bookings.length === 0 ? t.noBookings : t.noUpcomingBookings}</strong>
                <span>{bookings.length === 0 ? t.noBookingsHint : t.noUpcomingHint}</span>
                <a className="dashboard-empty-link" href="/#schedule" onClick={(event) => handleSectionLink(event, "schedule")}>{t.browseClasses}<span>↗</span></a>
              </div>
            )}
          </section>
        )}

        {page === "profile" && user && (
          <section className="profile-page" aria-labelledby="profile-title">
            <div className="profile-page-heading">
              <div className="section-kicker"><span>03</span> / {t.myProfile}</div>
              <h1 id="profile-title">{t.myProfile}<span className="heading-period">.</span></h1>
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
                      maxLength={254}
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
                      <dd>{user.email}</dd>
                    </div>
                    <div>
                      <dt>{t.accountRole}</dt>
                      <dd>{roleLabel(user.role, t)}</dd>
                    </div>
                  </dl>
                  <button className="outline-button profile-edit-button" type="button" onClick={beginProfileEdit}>
                    {t.editProfile}<span aria-hidden="true">↗</span>
                  </button>
                </>
              )}
              {profileError && <div className="message message-error profile-message" role="alert" aria-atomic="true"><span aria-hidden="true">!</span>{profileError}<button type="button" onClick={() => setProfileError("")} aria-label={t.dismissMessage}>×</button></div>}
              {profileNotice && <div className="message message-success profile-message" role="status" aria-live="polite" aria-atomic="true"><span aria-hidden="true">✓</span>{profileNotice}<button type="button" onClick={() => setProfileNotice("")} aria-label={t.dismissMessage}>×</button></div>}
            </div>
          </section>
        )}

        {(page === "bookings" || page === "profile" || page === "trainers") && !user && loading && (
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
                  <label>{t.specialization}<input required minLength={2} maxLength={50} value={trainerDraft.specialization} onChange={(event) => setTrainerDraft((current) => ({ ...current, specialization: event.target.value }))} disabled={trainerBusy} /></label>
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

        {page === "home" && isManager && (
          <section className="management-section" id="studio-tools">
            <div className="management-heading">
              <div>
                <div className="section-kicker"><span>{user ? "03" : "02"}</span> / {t.manage}</div>
                <h2>{t.classEditor}<span className="heading-period">.</span></h2>
              </div>
              {!showClassForm && <button className="outline-button" onClick={startNewClass}>+ {t.newClass}</button>}
            </div>
            <p className="management-copy">{t.roleHelp}</p>
            {showClassForm && (
              <form className="editor-form" onSubmit={(event) => void saveClass(event)}>
                <div className="editor-title-row">
                  <h3>{editingClassId ? t.editClass : t.newClass}</h3>
                  <button type="button" className="close-button" aria-label={t.close} onClick={() => { setShowClassForm(false); setEditingClassId(null); }}>×</button>
                </div>
                <div className="editor-grid">
                  <label>{t.className}<input required minLength={2} maxLength={120} value={classDraft.title} onChange={(event) => updateClassDraft("title", event.target.value)} /></label>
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
                  <label>{t.capacity}<input required type="number" min={1} max={1000} value={classDraft.capacity} onChange={(event) => updateClassDraft("capacity", event.target.value)} /></label>
                </div>
                <div className="editor-actions">
                  <button className="submit-button compact" type="submit" disabled={busy}>{editingClassId ? t.saveClass : t.addClass}<span>↗</span></button>
                  <button type="button" className="text-button" onClick={() => { setShowClassForm(false); setEditingClassId(null); }}>{t.discard}</button>
                </div>
              </form>
            )}
          </section>
        )}

        {page === "home" && isAdmin && token && <AdminOverview token={token} language={language} />}
        {page === "home" && isAdmin && token && <AdminPayments token={token} language={language} />}

        {page === "home" && isAdmin && (
          <section className="management-section people-section">
            <div className="management-heading">
              <div>
                <div className="section-kicker"><span>{user ? "04" : "03"}</span> / {t.roleAdmin}</div>
                <h2>{t.members}<span className="heading-period">.</span></h2>
              </div>
            </div>
            <form className="person-create-form" onSubmit={(event) => void createPerson(event)}>
              <div className="person-form-title"><span className="small-plus">+</span><strong>{t.addPerson}</strong></div>
              <div className="person-create-grid">
                <label>{t.fullName}<input required minLength={2} maxLength={100} value={personDraft.name} onChange={(event) => setPersonDraft({ ...personDraft, name: event.target.value })} /></label>
                <label>{t.email}<input required type="email" maxLength={254} value={personDraft.email} onChange={(event) => setPersonDraft({ ...personDraft, email: event.target.value })} /></label>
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
                    <div className="person-main"><strong>{person.name}</strong><span>{person.email}</span></div>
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
      </main>

      <footer className="footer">
        <a className="brand footer-brand" href="#"><span className="brand-mark"><span /></span><span>form <i>&amp;</i> field</span></a>
        <span>{t.footer}</span>
        <span>{t.footerLocation}</span>
      </footer>
    </div>
  );
}

function DashboardBookingCard(props: {
  booking: Booking;
  language: Language;
  t: Record<string, string>;
  busy: boolean;
  token: string;
  payment?: MyBookingPayment;
  onPaid: (message: string) => void;
  onCancel: () => void;
}) {
  const { booking, language, t } = props;
  const gymClass = booking.gym_class;
  const startsAt = new Date(gymClass.starts_at);
  const locale = getDateLocale(language);
  const date = new Intl.DateTimeFormat(locale, {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(startsAt);
  const time = new Intl.DateTimeFormat(locale, {
    hour: "2-digit",
    minute: "2-digit",
  }).format(startsAt);

  return (
    <article className="dashboard-booking">
      <div className="dashboard-booking-mark" aria-hidden="true">✳</div>
      <div className="dashboard-booking-main">
        <div className="dashboard-booking-kicker">{t.upcomingClasses}</div>
        <h4>{gymClass.title}</h4>
        <div className="dashboard-booking-facts">
          <span><strong>{t.trainer}:</strong> {gymClass.trainer}</span>
          <span><strong>{t.startTime}:</strong> <time dateTime={gymClass.starts_at}>{date} · {time}</time></span>
          <span><strong>{t.location}:</strong> {gymClass.location || t.location}</span>
        </div>
      </div>
      <div className="dashboard-booking-actions">
        <span className="dashboard-booking-status">
          <span aria-hidden="true" />
          {booking.status === "booked"
            ? t.statusBooked
            : booking.status === "cancelled"
              ? t.statusCancelled
              : t.statusUnknown}
        </span>
        {props.payment && (
          <PaymentBox
            token={props.token}
            payment={props.payment}
            language={language}
            disabled={props.busy}
            onPaid={props.onPaid}
          />
        )}
        <button
          className="book-button is-booked dashboard-cancel-button"
          onClick={props.onCancel}
          disabled={props.busy}
          aria-label={t.cancel + ": " + gymClass.title}
        >
          {t.cancel}<span aria-hidden="true">×</span>
        </button>
      </div>
    </article>
  );
}

function ClassCard(props: {
  gymClass: GymClass;
  language: Language;
  t: Record<string, string>;
  booked: boolean;
  loggedIn: boolean;
  manager: boolean;
  busy: boolean;
  index: number;
  onBook: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { gymClass, language, t } = props;
  const start = new Date(gymClass.starts_at);
  const dateLocale = getDateLocale(language);
  const day = new Intl.DateTimeFormat(dateLocale, { day: "2-digit" }).format(start);
  const month = new Intl.DateTimeFormat(dateLocale, { month: "short" }).format(start).replace(".", "").toUpperCase();
  const time = new Intl.DateTimeFormat(dateLocale, { hour: "2-digit", minute: "2-digit" }).format(start);
  const full = gymClass.remaining_capacity <= 0;
  return (
    <article className="class-card">
      <div className="class-date">
        <span>{month}</span>
        <strong>{day}</strong>
        <small>{time}</small>
      </div>
      <div className="class-info">
        <div className="class-index">{t.classIndex} / {String(props.index + 1).padStart(2, "0")}</div>
        <h3>{gymClass.title}</h3>
        <p>{gymClass.description || t.defaultClassDescription}</p>
        <div className="class-meta">
          <span className="trainer-avatar">{gymClass.trainer.slice(0, 1).toUpperCase()}</span>
          <span>{gymClass.trainer}</span><i />
          <span>{gymClass.duration_minutes} {t.minutes}</span><i />
          <span>{gymClass.location || t.location}</span>
        </div>
      </div>
      <div className="class-action">
        <span className={"availability " + (full ? "unavailable" : "")}>
          <span className="availability-dot" />
          {full ? t.full : gymClass.remaining_capacity + " " + t.spaces}
        </span>
        <button
          className={"book-button " + (props.booked ? "is-booked" : "")}
          onClick={props.onBook}
          disabled={props.busy || (full && !props.booked)}
        >
          {props.booked ? t.cancel : props.loggedIn ? t.book : t.signInToBook}
          <span>{props.booked ? "×" : "↗"}</span>
        </button>
        {props.manager && <div className="class-admin-actions"><button onClick={props.onEdit}>{t.editClass}</button><button onClick={props.onDelete}>{t.delete}</button></div>}
      </div>
    </article>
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
