// AI support chat: floating button + chat window (owner: Nazym, Weeks 13-14).
// Sends the question to POST /api/support/chat (backend/app/support.py), together
// with the class schedule and the user's own bookings that the website already shows.
// Week 14: past bookings are sent too, so the backend can pick personal recommendations
// (backend/app/recommendations.py), and the conversation survives a page reload.
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { Booking, GymClass, Language } from "./types";
import "./support-chat.css";

const API_ROOT = (import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "")) ||
  (import.meta.env.DEV ? "http://localhost:8000" : "");
const SUPPORT_REQUEST_TIMEOUT_MS = 21_000;
const STORED_MESSAGES = 30;

// sessionStorage (not localStorage): the chat survives a reload, but is gone when the
// tab is closed, so the next person on a shared computer does not see it.
function storageKey(userId: number) {
  return `gym-support-chat-${userId}`;
}

function loadMessages(userId: number): ChatMessage[] {
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(storageKey(userId)) ?? "[]");
    return Array.isArray(saved) ? saved.filter((item) => item && typeof item.text === "string").slice(-STORED_MESSAGES) : [];
  } catch {
    return [];
  }
}

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  source?: "ai" | "faq";
}

const labels = {
  en: {
    open: "Open AI support", close: "Close", title: "AI support", subtitle: "Ask about classes, bookings and payments",
    greeting: "Hi! I can help with the class schedule, your bookings and payments. What would you like to know?",
    placeholder: "Type your question…", send: "Send", thinking: "Thinking…",
    error: "Could not get an answer. Please try again.", tooMany: "Too many questions. Please wait a few minutes.",
    faqNote: "Quick answer", disclaimer: "AI can make mistakes. Check important details on the Classes page.",
    newChat: "New chat",
    suggestions: ["Recommend a class for me", "What classes are tomorrow?", "What are my bookings?", "How do I cancel a booking?"],
  },
  ru: {
    open: "Открыть AI-помощника", close: "Закрыть", title: "AI-помощник", subtitle: "Вопросы о занятиях, бронях и оплате",
    greeting: "Здравствуйте! Помогу с расписанием, вашими бронированиями и оплатой. Что вас интересует?",
    placeholder: "Введите вопрос…", send: "Отправить", thinking: "Думаю…",
    error: "Не удалось получить ответ. Попробуйте ещё раз.", tooMany: "Слишком много вопросов. Подождите несколько минут.",
    faqNote: "Быстрый ответ", disclaimer: "AI может ошибаться. Проверяйте важное на странице «Занятия».",
    newChat: "Новый чат",
    suggestions: ["Посоветуйте мне занятие", "Какие занятия завтра?", "Какие у меня брони?", "Как отменить бронирование?"],
  },
  kk: {
    open: "AI көмекшіні ашу", close: "Жабу", title: "AI көмекші", subtitle: "Сабақтар, брондар және төлем туралы сұраңыз",
    greeting: "Сәлеметсіз бе! Сабақ кестесі, брондауларыңыз және төлем бойынша көмектесемін. Не білгіңіз келеді?",
    placeholder: "Сұрағыңызды жазыңыз…", send: "Жіберу", thinking: "Ойланып жатырмын…",
    error: "Жауап алу мүмкін болмады. Қайталап көріңіз.", tooMany: "Сұрақ тым көп. Бірнеше минут күтіңіз.",
    faqNote: "Жылдам жауап", disclaimer: "AI қателесуі мүмкін. Маңыздысын «Сабақтар» бетінен тексеріңіз.",
    newChat: "Жаңа чат",
    suggestions: ["Маған сабақ ұсыныңыз", "Ертең қандай сабақтар бар?", "Менің брондауларым қандай?", "Брондаудан қалай бас тартамын?"],
  },
} satisfies Record<Language, Record<string, string | string[]>>;

function classContext(item: GymClass) {
  return {
    class_id: item.id,
    title: item.title.slice(0, 120),
    trainer: (item.trainer ?? "").slice(0, 100),
    class_type: item.class_type ?? null,
    starts_at: item.starts_at,
    duration_minutes: item.duration_minutes,
    location: (item.branch_name ? `${item.branch_name}, ${item.location}` : item.location)?.slice(0, 200) ?? null,
    remaining_capacity: item.remaining_capacity,
    price: item.price !== undefined && item.price !== null ? String(item.price) : null,
  };
}

// Gemini marks class names as **bold**. Turn only that into <strong>; everything else
// stays plain text, so the answer can never inject HTML into the page.
function renderText(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4
      ? <strong key={index}>{part.slice(2, -2)}</strong>
      : part.replace(/^\* /gm, "• "),
  );
}

export default function SupportChat(props: {
  token: string;
  userId: number;
  language: Language;
  classes: GymClass[];
  bookings: Booking[];
}) {
  const t = labels[props.language];
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>(() => loadMessages(props.userId));
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Keep the newest message in view and focus the input when the window opens.
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);
  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  // Save the conversation for this user (a different user gets their own, empty chat).
  useEffect(() => {
    try {
      window.sessionStorage.setItem(storageKey(props.userId), JSON.stringify(messages.slice(-STORED_MESSAGES)));
    } catch {
      // Storage can be full or blocked (private mode): the chat still works without it.
    }
  }, [messages, props.userId]);

  function startNewChat() {
    setMessages([]);
    setError("");
    inputRef.current?.focus();
  }

  async function ask(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    const history = messages.slice(-8).map(({ role, text: turn }) => ({ role, text: turn.slice(0, 2000) }));
    setMessages((current) => [...current, { role: "user", text }]);
    setDraft("");
    setError("");
    setBusy(true);
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), SUPPORT_REQUEST_TIMEOUT_MS);
    try {
      const now = Date.now();
      const upcoming = props.classes
        .filter((item) => new Date(item.starts_at).getTime() >= now)
        .sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime())
        .slice(0, 40);
      const response = await fetch(API_ROOT + "/api/support/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + props.token },
        signal: controller.signal,
        body: JSON.stringify({
          message: text.slice(0, 1000),
          language: props.language,
          history,
          context: {
            classes: upcoming.map(classContext),
            // Upcoming active bookings, and finished ones (only to learn what the user likes).
            my_bookings: props.bookings
              .filter((item) => item.status === "booked" && new Date(item.gym_class.starts_at).getTime() >= now)
              .slice(0, 20).map((item) => classContext(item.gym_class)),
            booking_history: props.bookings
              .filter((item) => item.status !== "cancelled" && new Date(item.gym_class.starts_at).getTime() < now)
              .sort((a, b) => new Date(b.gym_class.starts_at).getTime() - new Date(a.gym_class.starts_at).getTime())
              .slice(0, 30).map((item) => classContext(item.gym_class)),
          },
        }),
      });
      if (response.status === 429) throw new Error("rate");
      if (!response.ok) throw new Error(String(response.status));
      const data = (await response.json()) as { reply: string; source: "ai" | "faq" };
      setMessages((current) => [...current, { role: "assistant", text: data.reply, source: data.source }]);
    } catch (reason) {
      setError(reason instanceof Error && reason.message === "rate" ? t.tooMany : t.error);
    } finally {
      window.clearTimeout(timeout);
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void ask(draft);
  }

  return (
    <>
      {open && (
        <section className="support-chat" role="dialog" aria-label={t.title}>
          <header className="support-chat-header">
            <span className="support-chat-avatar" aria-hidden="true">✳</span>
            <div>
              <strong>{t.title}</strong>
              <small>{t.subtitle}</small>
            </div>
            {messages.length > 0 && (
              <button type="button" className="support-chat-reset" onClick={startNewChat} disabled={busy}>{t.newChat}</button>
            )}
            <button type="button" className="support-chat-close" aria-label={t.close} onClick={() => setOpen(false)}>×</button>
          </header>

          <div className="support-chat-messages" ref={listRef} aria-live="polite">
            <div className="support-message from-assistant">{t.greeting}</div>
            {messages.length === 0 && (
              <div className="support-suggestions">
                {t.suggestions.map((suggestion) => (
                  <button type="button" key={suggestion} onClick={() => void ask(suggestion)}>{suggestion}</button>
                ))}
              </div>
            )}
            {messages.map((message, index) => (
              <div key={index} className={`support-message from-${message.role}`}>
                {message.source === "faq" && <span className="support-faq-tag">{t.faqNote}</span>}
                {message.role === "assistant" ? renderText(message.text) : message.text}
              </div>
            ))}
            {busy && <div className="support-message from-assistant support-typing">{t.thinking}</div>}
            {error && <div className="support-error" role="alert">{error}</div>}
          </div>

          <form className="support-chat-form" onSubmit={submit}>
            <input
              ref={inputRef}
              value={draft}
              maxLength={1000}
              placeholder={t.placeholder}
              onChange={(event) => setDraft(event.target.value)}
              aria-label={t.placeholder}
            />
            <button type="submit" disabled={busy || !draft.trim()} aria-label={t.send}>↑</button>
          </form>
          <p className="support-disclaimer">{t.disclaimer}</p>
        </section>
      )}

      <button
        type="button"
        className={`support-chat-launcher${open ? " is-open" : ""}`}
        aria-label={open ? t.close : t.open}
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {open ? "×" : (
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d="M5 18.5 3.5 21l.6-4A8.5 8.5 0 1 1 12 20.5a8.4 8.4 0 0 1-4.2-1.1z" />
            <path d="M8.5 11h.01M12 11h.01M15.5 11h.01" />
          </svg>
        )}
      </button>
    </>
  );
}
