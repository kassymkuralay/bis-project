import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/api.ts", import.meta.url), "utf8");

async function loadClient({ shortTimeout = false, apiRoot = '"http://testserver"' } = {}) {
  let code = source.replace(
    'const API_ROOT = (import.meta.env.VITE_API_URL?.trim().replace(/\\/+$/, "")) ||\n  (import.meta.env.DEV ? "http://localhost:8000" : "");',
    `const API_ROOT = ${apiRoot};`,
  );
  if (shortTimeout) code = code.replace("const REQUEST_TIMEOUT_MS = 30_000;", "const REQUEST_TIMEOUT_MS = 5;");
  const compiled = ts.transpileModule(code, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
}

test("a production build without VITE_API_URL fails clearly instead of calling localhost", async () => {
  const previousFetch = globalThis.fetch;
  let count = 0;
  globalThis.fetch = async () => {
    count += 1;
    return new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api, ApiError } = await loadClient({ apiRoot: '""' });
    await assert.rejects(api.classes(), (error) => {
      assert.ok(error instanceof ApiError);
      assert.match(error.message, /server connection is not configured/i);
      return true;
    });
    assert.equal(count, 0);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("overlapping read requests share one in-flight fetch", async () => {
  const previousFetch = globalThis.fetch;
  let count = 0;
  globalThis.fetch = async () => {
    count += 1;
    await new Promise((resolve) => setTimeout(resolve, 10));
    return new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    const [first, second] = await Promise.all([api.classes(), api.classes()]);
    assert.deepEqual(first, []);
    assert.deepEqual(second, []);
    assert.equal(count, 1);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("only stable public catalogs are cached; member and availability reads stay fresh", async () => {
  const previousFetch = globalThis.fetch;
  const counts = new Map();
  globalThis.fetch = async (url) => {
    const path = new URL(String(url)).pathname;
    counts.set(path, (counts.get(path) ?? 0) + 1);
    return new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    await api.trainers();
    await api.trainers();
    await api.bookings("member-token");
    await api.bookings("member-token");
    await api.classes();
    await api.classes();
    assert.equal(counts.get("/api/trainers"), 1);
    assert.equal(counts.get("/api/me/bookings"), 2);
    assert.equal(counts.get("/api/classes"), 2);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("catalog search uses one public request for classes, trainers, and branches", async () => {
  const previousFetch = globalThis.fetch;
  let seenUrl = "";
  let seenHeaders;
  const expected = { classes: [], trainers: [], branches: [] };
  globalThis.fetch = async (url, init) => {
    seenUrl = String(url);
    seenHeaders = new Headers(init?.headers);
    return new Response(JSON.stringify(expected), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    assert.deepEqual(await api.search("Gym East"), expected);
    assert.equal(new URL(seenUrl).pathname, "/api/search");
    assert.equal(new URL(seenUrl).searchParams.get("q"), "Gym East");
    assert.equal(seenHeaders.has("Authorization"), false);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("an in-flight catalog GET cannot repopulate stale cache after a mutation", async () => {
  const previousFetch = globalThis.fetch;
  let getCount = 0;
  let resolveOldGet;
  globalThis.fetch = async (url, init) => {
    if (init.method === "POST") {
      return new Response(JSON.stringify({ id: 1, full_name: "New Trainer" }), {
        status: 201, headers: { "Content-Type": "application/json" },
      });
    }
    getCount += 1;
    if (getCount === 1) {
      return new Promise((resolve) => { resolveOldGet = resolve; });
    }
    return new Response(JSON.stringify([{ id: 2, full_name: "Fresh Trainer" }]), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };
  try {
    const { api, clearReadCache } = await loadClient();
    clearReadCache();
    const oldRead = api.trainers();
    await new Promise((resolve) => setImmediate(resolve));
    await api.createTrainer("staff-token", { full_name: "New Trainer" });
    const freshRead = await api.trainers();
    resolveOldGet(new Response(JSON.stringify([{ id: 1, full_name: "Stale Trainer" }]), {
      status: 200, headers: { "Content-Type": "application/json" },
    }));
    await oldRead;
    const afterRace = await api.trainers();
    assert.deepEqual(freshRead, [{ id: 2, full_name: "Fresh Trainer" }]);
    assert.deepEqual(afterRace, freshRead);
    assert.equal(getCount, 2);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("a transient network failure is retried once for a read request", async () => {
  const previousFetch = globalThis.fetch;
  let count = 0;
  globalThis.fetch = async () => {
    count += 1;
    if (count === 1) throw new TypeError("Failed to fetch");
    return new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    assert.deepEqual(await api.classes(), []);
    assert.equal(count, 2);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("a temporary gateway response is retried once for a read request", async () => {
  const previousFetch = globalThis.fetch;
  let count = 0;
  globalThis.fetch = async () => {
    count += 1;
    return count === 1
      ? new Response(JSON.stringify({ detail: "temporarily unavailable" }), { status: 503 })
      : new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    assert.deepEqual(await api.classes(), []);
    assert.equal(count, 2);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("mutations are never automatically retried after a network failure", async () => {
  const previousFetch = globalThis.fetch;
  let count = 0;
  globalThis.fetch = async () => {
    count += 1;
    throw new TypeError("Failed to fetch");
  };
  try {
    const { api } = await loadClient();
    await assert.rejects(api.book("member-token", 4), TypeError);
    assert.equal(count, 1);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("a stalled API request times out with a retryable API error", async () => {
  const previousFetch = globalThis.fetch;
  globalThis.fetch = (_url, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
  });
  try {
    const { api, ApiError } = await loadClient({ shortTimeout: true });
    await assert.rejects(api.classes(), (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.message, "The request timed out. Please try again.");
      return true;
    });
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("a stalled response body also times out", async () => {
  const previousFetch = globalThis.fetch;
  globalThis.fetch = (_url, init) => new Promise((resolve) => {
    const stream = new ReadableStream({
      start(controller) {
        init.signal.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")));
      },
    });
    resolve(new Response(stream, { status: 200, headers: { "Content-Type": "application/json" } }));
  });
  try {
    const { api, ApiError } = await loadClient({ shortTimeout: true });
    await assert.rejects(api.classes(), (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.message, "The request timed out. Please try again.");
      return true;
    });
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("payment requests send only the selected checkout option and card details to the add-card endpoint", async () => {
  const previousFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (url, init) => {
    requests.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : null });
    return new Response(JSON.stringify({ id: 1, provider: "demo", brand: "Visa", last4: "4242", is_active: true, created_at: null }), {
      status: 201,
      headers: { "Content-Type": "application/json" },
    });
  };
  try {
    const { api } = await loadClient();
    await api.addPaymentMethod("token", "4242424242424242", "12/99");
    await api.demoPayClass("token", 12, "apple_pay");
    await api.demoPayClass("token", 12, 7);
    await api.startMembershipCheckout("token", 4, null, "apple_pay");
    assert.deepEqual(requests.map((request) => request.body), [
      { card_number: "4242424242424242", expiry: "12/99" },
      { payment_method: "apple_pay" },
      { payment_method_id: 7 },
      { branch_id: null, payment_method: "apple_pay" },
    ]);
    assert.equal(requests[0].url, "http://testserver/api/me/payment-methods");
    assert.equal(requests[1].url, "http://testserver/api/classes/12/checkout");
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("Trainer dashboard, code reveal and member check-in use their protected API routes", async () => {
  const previousFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (url, init) => {
    requests.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : null });
    const body = String(url).endsWith("/api/trainer/dashboard")
      ? { upcoming_classes: [], past_classes: [] }
      : String(url).endsWith("/check-in")
        ? { booking_id: 9, status: "attended", checked_in_at: "2026-11-23T10:00:00Z" }
        : { class_id: 4, code: "012345", starts_at: "2026-11-23T10:00:00Z", expires_at: "2026-11-23T10:15:00Z" };
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    await api.trainerDashboard("trainer-token");
    await api.trainerCheckInCode("trainer-token", 4);
    await api.memberAttendance("member-token");
    await api.checkInBooking("member-token", 9, "012345");
    assert.deepEqual(requests.map(({ url, method, body }) => ({ path: new URL(url).pathname, method, body })), [
      { path: "/api/trainer/dashboard", method: undefined, body: null },
      { path: "/api/trainer/classes/4/check-in-code", method: "POST", body: null },
      { path: "/api/me/attendance", method: undefined, body: null },
      { path: "/api/me/bookings/9/check-in", method: "POST", body: { code: "012345" } },
    ]);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

test("guest-pass validation and booking send the code only in authenticated request bodies", async () => {
  const previousFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (url, init) => {
    requests.push({
      url: String(url),
      method: init.method,
      headers: new Headers(init.headers),
      body: init.body ? JSON.parse(init.body) : null,
    });
    return new Response(JSON.stringify({
      id: 51, status: "confirmed", created_at: null,
      booking_type: "guest_pass", membership_name: null,
      gym_class: { id: 7, title: "Yoga" },
      valid: true, class_id: 7, original_price: "3000.00", final_price: "0.00", currency: "KZT",
      expires_at: "2026-12-05T12:00:00Z",
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const { api } = await loadClient();
    await api.validateGuestPass("member-token", 7, "a-secure-one-time-code-value");
    await api.book("member-token", 7, undefined, "a-secure-one-time-code-value");
    assert.deepEqual(requests.map(({ url, method, body }) => ({ path: new URL(url).pathname, method, body })), [
      { path: "/api/classes/7/guest-pass/validate", method: "POST", body: { code: "a-secure-one-time-code-value" } },
      { path: "/api/classes/7/book", method: "POST", body: { guest_pass_code: "a-secure-one-time-code-value" } },
    ]);
    assert.ok(requests.every((request) => request.headers.get("Authorization") === "Bearer member-token"));
    assert.ok(requests.every((request) => !request.url.includes("a-secure-one-time-code-value")));
  } finally {
    globalThis.fetch = previousFetch;
  }
});
