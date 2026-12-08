import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  request,
  SESSION_EXPIRED_EVENT,
  setAccessToken,
} from "../api/client";

describe("API client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setAccessToken(null);
  });

  it("sends the bearer token and surfaces structured backend errors", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ error: { code: "invalid_symbol", message: "Unsupported symbol." } }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("unit-test-token");

    await expect(request("/stocks")).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      code: "invalid_symbol",
      message: "Unsupported symbol.",
    } satisfies Partial<ApiError>);
    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/api\/stocks$/);
    const headers = new Headers(options.headers);
    expect(headers.get("Authorization")).toBe("Bearer unit-test-token");
    expect(headers.get("Accept")).toBe("application/json");
  });

  it("does not treat an unreadable successful response as valid JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not-json", { status: 200 })));
    await expect(request("/stocks")).rejects.toThrow("unreadable response");
  });

  it("announces an expired authenticated session after a 401 response", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 401 }));
    const onExpired = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("expired-token");
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);

    await expect(request("/projects")).rejects.toMatchObject({ status: 401 });

    expect(onExpired).toHaveBeenCalledOnce();
    window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  });
});
