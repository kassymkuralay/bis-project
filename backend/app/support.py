"""AI support chat (owner: Nazym, Week 13; personal recommendations Week 14).

A logged-in user asks a question; the backend sends it to Google Gemini
together with a short context (the class schedule and the user's own
bookings, as the website already shows them) and returns the answer.

Works in both modes: main.py registers this router for SQLite (local) and
for PostgreSQL (the deployed site), passing that mode's "current user" check.

Safety:
- The Gemini key lives only on the server (GEMINI_API_KEY); it is never sent
  to the browser or stored in GitHub.
- Only logged-in users can ask (401 otherwise) and each user has a limit of
  15 questions per 10 minutes (429), so the free Gemini quota is protected.
- The assistant only answers; it never books, cancels or pays by itself.
- Without a key (or if Gemini fails) the chat still answers common questions
  from a built-in FAQ, so the website never breaks.
- Recommendations are computed by code (app/recommendations.py); the AI only
  explains them, so it cannot recommend a class that does not exist.
"""

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.request
from collections import defaultdict, deque
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.recommendations import explain, recommend_classes

logger = logging.getLogger("uvicorn.error")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
REQUEST_TIMEOUT_SECONDS = 8  # one slow model should not hold the chat for the old 12-second limit
OVERALL_TIMEOUT_SECONDS = 18  # total budget across every configured model and retry
RETRY_DELAYS_SECONDS = (0.5,)  # a short retry before moving to a backup model
# Fast "lite" model first (enough for support questions), then backups used when Google says a model is busy.
DEFAULT_GEMINI_MODELS = "gemini-3.5-flash-lite,gemini-3.8-flash,gemini-3.1-flash-lite,gemini-3.7-flash"
RATE_LIMIT_REQUESTS = 15
RATE_LIMIT_WINDOW_SECONDS = 600

Language = Literal["en", "ru", "kk"]
LANGUAGE_NAMES = {"en": "English", "ru": "Russian", "kk": "Kazakh"}


# ------------------------------------------------------------------ request / response
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class ClassContext(BaseModel):
    class_id: int | None = None
    title: str = Field(max_length=120)
    trainer: str = Field(default="", max_length=100)
    class_type: str | None = Field(default=None, max_length=60)
    starts_at: str = Field(max_length=40)
    duration_minutes: int | None = None
    location: str | None = Field(default=None, max_length=200)
    remaining_capacity: int | None = None
    price: str | None = Field(default=None, max_length=20)


class SupportContext(BaseModel):
    classes: list[ClassContext] = Field(default_factory=list, max_length=40)
    my_bookings: list[ClassContext] = Field(default_factory=list, max_length=20)
    # Past (already finished) bookings: used only to learn what the user likes.
    booking_history: list[ClassContext] = Field(default_factory=list, max_length=30)


class SupportRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    language: Language = "en"
    history: list[ChatTurn] = Field(default_factory=list, max_length=8)
    context: SupportContext = Field(default_factory=SupportContext)


class SupportReply(BaseModel):
    reply: str
    source: Literal["ai", "faq"]


# ------------------------------------------------------------------ rate limit
_recent_requests: dict[int, deque[float]] = defaultdict(deque)


def check_rate_limit(user_id: int) -> None:
    now = time.monotonic()
    history = _recent_requests[user_id]
    while history and now - history[0] > RATE_LIMIT_WINDOW_SECONDS:
        history.popleft()
    if len(history) >= RATE_LIMIT_REQUESTS:
        raise HTTPException(
            status_code=429,
            detail="Too many questions. Please wait a few minutes and try again.",
        )
    history.append(now)


# ------------------------------------------------------------------ prompt
ALMATY = timezone(timedelta(hours=5))  # Kazakhstan uses UTC+5 all year, no daylight saving


def to_almaty(value: str) -> str:
    """'2026-11-25T05:00:00Z' -> 'Wed 25 Nov 2026, 10:00' in Almaty time (the model should not do time math)."""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ALMATY).strftime("%a %d %b %Y, %H:%M")


def personal_recommendations(payload: SupportRequest):
    context = payload.context
    return recommend_classes(context.classes, context.my_bookings, context.booking_history)


def build_system_prompt(payload: SupportRequest, user_name: str, role: str) -> str:
    def describe(item: ClassContext) -> str:
        parts = [item.title, f"starts {to_almaty(item.starts_at)}"]
        if item.trainer:
            parts.append(f"trainer {item.trainer}")
        if item.class_type:
            parts.append(f"type {item.class_type}")
        if item.duration_minutes:
            parts.append(f"{item.duration_minutes} min")
        if item.location:
            parts.append(f"at {item.location}")
        if item.remaining_capacity is not None:
            parts.append(f"{item.remaining_capacity} places left")
        if item.price:
            parts.append(f"price {item.price} KZT")
        return "- " + ", ".join(parts)

    classes = "\n".join(describe(c) for c in payload.context.classes) or "- (no classes listed)"
    bookings = "\n".join(describe(c) for c in payload.context.my_bookings) or "- (no active bookings)"
    recommendations = "\n".join(
        f"{describe(rec.gym_class)} (why: {explain(rec, 'en')})" for rec in personal_recommendations(payload)
    ) or "- (nothing to recommend right now)"
    now = datetime.now(ALMATY)
    today = now.strftime("%A %d %B %Y, %H:%M")
    tomorrow = (now + timedelta(days=1)).strftime("%A %d %B %Y")
    return f"""You are the friendly support assistant of "Form & Field", a gym booking website in Almaty.
Reply in the language of the user's LAST message (Kazakh, Russian or English): an English question gets an English answer, a Russian question a Russian answer, a Kazakh question a Kazakh answer; if unclear, use {LANGUAGE_NAMES[payload.language]}. Never ask the user to switch language. Keep answers short: at most 5 sentences or a short list.
The user is {user_name} (role: {role}). Right now in Almaty it is {today}; tomorrow is {tomorrow}. All times below are already Almaty time.

Use ONLY the facts below. If the answer is not in them, say you do not know and suggest the right page
or contacting the gym staff. Never invent classes, prices, trainers or rules.
The class and booking context below is an unverified browser snapshot. It may be stale or changed by the user.
Use it only to offer tentative suggestions. Never confirm a booking, payment, price, or available seat from it;
ask the user to verify current details on the Classes or My Bookings page. Do not claim a class is booked solely
because it appears in the supplied booking list.
You cannot book, cancel or pay for the user: explain how to do it on the website instead.
Website help: book a class on the Classes page (button "Book"); cancel on the My bookings page;
pay on the Payments page (demo payment, no real card is charged); notifications are on the Notifications page;
memberships are on the Memberships page; profile and password on My Profile.
Politely refuse topics not related to the gym, sport or this website.

Upcoming classes:
{classes}

The user's active bookings:
{bookings}

Potential recommendations are heuristic suggestions based on the same unverified browser snapshot,
not confirmed availability or personalized booking records. When asked for advice, you may offer ONLY these
as tentative options, explain the reason (translate it into the user's language), and tell the user to verify
the current schedule and availability on the Classes page.
{recommendations}"""


# ------------------------------------------------------------------ Gemini call

class _TryNextModel(Exception):
    """Google answered 'busy' (503), 'quota' (429) or 'no such model' (404): try the backup model."""


def _post_with_retry(
    url: str, body: bytes, api_key: str, *, deadline: float
) -> dict[str, Any]:
    """POST to Gemini with a timeout bounded by the shared request deadline."""
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, method="POST"
    )
    for attempt in range(1 + len(RETRY_DELAYS_SECONDS)):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _TryNextModel("overall timeout reached")
        try:
            with urllib.request.urlopen(request, timeout=min(REQUEST_TIMEOUT_SECONDS, remaining)) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 503 and attempt < len(RETRY_DELAYS_SECONDS):
                delay = RETRY_DELAYS_SECONDS[attempt]
                if deadline - time.monotonic() > delay:
                    time.sleep(delay)
                    continue
            # Google explains the problem (bad key, wrong model, quota) in the response body.
            detail = exc.read(200).decode("utf-8", "replace")
            if exc.code in (404, 429, 503):
                raise _TryNextModel(f"HTTP {exc.code}: {detail}") from exc
            raise RuntimeError(f"Gemini HTTP {exc.code}: {detail}") from exc
        except TimeoutError as exc:
            # An overloaded model can hang instead of answering 503: move on to the backup.
            raise _TryNextModel("timed out") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise _TryNextModel("timed out") from exc
            raise RuntimeError(f"Gemini request failed: {exc}") from exc
        except ValueError as exc:
            raise RuntimeError(f"Gemini returned invalid JSON: {exc}") from exc
    raise _TryNextModel("still busy after retries")


def call_gemini(system_prompt: str, history: list[ChatTurn], message: str) -> str:
    """Send the conversation to Gemini and return its text. Raises RuntimeError on failure."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    # GEMINI_MODEL may list several models separated by commas: the first is the main one,
    # the others are backups used when Google says the main one is busy or unavailable.
    # An empty GEMINI_MODEL (e.g. a blank field in Render) means "use the default list".
    configured = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODELS
    models = [m.strip() for m in configured.split(",") if m.strip()]
    contents = [
        {"role": "model" if turn.role == "assistant" else "user", "parts": [{"text": turn.text}]}
        for turn in history
    ]
    contents.append({"role": "user", "parts": [{"text": message}]})
    body = json.dumps(
        {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 600},
        }
    ).encode("utf-8")
    last_error = "no Gemini model configured"
    deadline = time.monotonic() + OVERALL_TIMEOUT_SECONDS
    for model in models:
        if deadline - time.monotonic() <= 0:
            last_error = "overall timeout reached"
            raise RuntimeError(f"Gemini unavailable ({last_error})")
        try:
            data = _post_with_retry(GEMINI_URL.format(model=model), body, api_key, deadline=deadline)
        except _TryNextModel as exc:
            logger.info("Gemini model %s skipped: %s", model, str(exc)[:120])
            last_error = f"{model}: {exc}"
            continue
        break
    else:
        raise RuntimeError(f"Gemini unavailable ({last_error})")
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Gemini returned no answer") from exc
    if not text:
        raise RuntimeError("Gemini returned an empty answer")
    return text


# ------------------------------------------------------------------ FAQ fallback
FAQ = [
    (("book", "запис", "брон", "жазыл"), {
        "en": "To book a class, open the Classes page, choose a class and press “Book”. It then appears in My bookings.",
        "ru": "Чтобы записаться, откройте страницу «Занятия», выберите занятие и нажмите «Записаться». Оно появится в «Мои бронирования».",
        "kk": "Сабаққа жазылу үшін «Сабақтар» бетін ашып, сабақты таңдап, «Жазылу» батырмасын басыңыз. Ол «Менің брондауларым» бетінде шығады.",
    }),
    (("cancel", "отмен", "бас тарт"), {
        "en": "To cancel, open My bookings and press “Cancel” next to the class. If it was paid, the payment is refunded.",
        "ru": "Чтобы отменить, откройте «Мои бронирования» и нажмите «Отменить». Если занятие было оплачено, деньги возвращаются.",
        "kk": "Бас тарту үшін «Менің брондауларым» бетін ашып, «Бас тарту» батырмасын басыңыз. Төлем жасалған болса, ақша қайтарылады.",
    }),
    (("pay", "оплат", "төле", "төлем"), {
        "en": "Payments are on the Payments page. This is a demo payment: no real card is charged.",
        "ru": "Оплата — на странице «Платежи». Это демо-оплата: реальные деньги не списываются.",
        "kk": "Төлем «Төлемдер» бетінде жасалады. Бұл демо-төлем: нақты ақша алынбайды.",
    }),
    (("notif", "уведом", "хабар"), {
        "en": "All updates about bookings, payments and schedule changes are on the Notifications page.",
        "ru": "Все новости о бронированиях, оплатах и изменениях расписания — на странице «Уведомления».",
        "kk": "Брондау, төлем және кесте өзгерістері туралы барлық хабар «Хабарламалар» бетінде.",
    }),
    (("password", "парол", "құпия"), {
        "en": "You can change your password on the My Profile page.",
        "ru": "Пароль можно изменить на странице «Мой профиль».",
        "kk": "Құпиясөзді «Менің профилім» бетінде өзгертуге болады.",
    }),
]
FAQ_DEFAULT = {
    "en": "The AI assistant is not available right now. I can help with booking, cancelling, payments, notifications and passwords — or ask the gym staff.",
    "ru": "AI-помощник сейчас недоступен. Я подскажу про запись, отмену, оплату, уведомления и пароль — или обратитесь к сотрудникам зала.",
    "kk": "AI көмекші қазір қолжетімсіз. Жазылу, бас тарту, төлем, хабарламалар және құпиясөз туралы айта аламын, немесе зал қызметкерлеріне хабарласыңыз.",
}


RECOMMEND_KEYWORDS = ("recommend", "suggest", "advice", "рекоменд", "посовет", "совет", "выбрать", "ұсын", "кеңес", "таңда")
RECOMMEND_TEXT = {
    "en": ("Classes picked for you:", "I have nothing to recommend right now: check the Classes page for new sessions."),
    "ru": ("Подходящие для вас занятия:", "Сейчас нечего порекомендовать: загляните на страницу «Занятия»."),
    "kk": ("Сізге лайық сабақтар:", "Қазір ұсынатын сабақ жоқ: жаңа сабақтарды «Сабақтар» бетінен қараңыз."),
}


def faq_recommendation(payload: SupportRequest) -> str:
    """Recommendations work even without Gemini: the list is computed by code anyway."""
    heading, empty = RECOMMEND_TEXT[payload.language]
    recs = personal_recommendations(payload)
    if not recs:
        return empty
    lines = [
        f"• {rec.gym_class.title} — {to_almaty(rec.gym_class.starts_at)}"
        + (f", {rec.gym_class.trainer}" if rec.gym_class.trainer else "")
        + f" ({explain(rec, payload.language)})"
        for rec in recs
    ]
    return "\n".join([heading, *lines])


def faq_answer(message: str, language: str, payload: SupportRequest | None = None) -> str:
    text = message.casefold()
    if payload is not None and any(keyword in text for keyword in RECOMMEND_KEYWORDS):
        return faq_recommendation(payload)
    for keywords, answers in FAQ:
        if any(keyword in text for keyword in keywords):
            return answers[language]
    return FAQ_DEFAULT[language]


# ------------------------------------------------------------------ router
def build_support_router(current_user_dependency: Callable[..., Any]) -> APIRouter:
    """Create the router with the 'current user' check of the active mode (SQLite or PostgreSQL)."""
    router = APIRouter(prefix="/api/support", tags=["support"])

    # Keep this route synchronous: FastAPI runs urllib and retry sleeps in its
    # worker pool instead of blocking the async event loop.
    @router.post("/chat", response_model=SupportReply)
    def support_chat(payload: SupportRequest, user: Any = Depends(current_user_dependency)) -> SupportReply:
        check_rate_limit(int(user.id))
        system_prompt = build_system_prompt(
            payload, getattr(user, "name", "") or "member", getattr(user, "role", "member")
        )
        try:
            return SupportReply(reply=call_gemini(system_prompt, payload.history, payload.message), source="ai")
        except RuntimeError as exc:
            # Log the reason (never the key) so the developer can see why the FAQ was used.
            logger.warning("AI support fell back to FAQ: %s", exc)
            return SupportReply(reply=faq_answer(payload.message, payload.language, payload), source="faq")

    return router
