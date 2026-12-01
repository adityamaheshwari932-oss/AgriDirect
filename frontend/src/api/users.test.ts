import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { ApiError } from "./errors";
import { AUTH_EVENTS, dispatchForbidden, dispatchUnauthorized } from "./events";
import { InMemoryTokenStorage, SessionTokenStorage, tokenStorage } from "./tokenStorage";
import { UsersApi } from "./users";

describe("UsersApi", () => {
  let mockFetch: ReturnType<typeof vi.fn>;
  let usersApi: UsersApi;

  beforeEach(() => {
    const storage = new InMemoryTokenStorage();
    storage.setToken("user-jwt-token");
    tokenStorage.setProvider(storage);

    mockFetch = vi.fn();
    vi.stubGlobal("fetch", mockFetch);

    usersApi = new UsersApi(new ApiClient("/api/v1"));
  });

  afterEach(() => {
    vi.restoreAllMocks();
    tokenStorage.clearToken();
  });

  const jsonResponse = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });

  it("fetches authenticated user profile via GET /users/me", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        id: "u-1",
        email: "farmer@example.com",
        role: "farmer",
        account_status: "active",
        verification_status: "verified",
      })
    );

    const user = await usersApi.getUserProfile();
    expect(user.email).toBe("farmer@example.com");
    expect(mockFetch).toHaveBeenCalledWith(
      "/api/v1/users/me",
      expect.objectContaining({ method: "GET" })
    );
    const headers = mockFetch.mock.calls[0][1].headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer user-jwt-token");
  });

  it("updates farmer, buyer, and unified profiles with expected PATCH payloads", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ id: "u-1", role: "farmer" }))
      .mockResolvedValueOnce(jsonResponse({ id: "u-2", role: "buyer" }))
      .mockResolvedValueOnce(jsonResponse({ id: "u-1", phone_number: "+919876543211" }));

    await usersApi.updateFarmerProfile({ farm_name: "Green Valley Farm", city: "Sehore" });
    await usersApi.updateBuyerProfile({ business_name: "Agri Mart", city: "Pune" });
    await usersApi.updateProfile({ phone_number: "+919876543211" });

    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/api/v1/users/me/farmer",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ farm_name: "Green Valley Farm", city: "Sehore" }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "/api/v1/users/me/buyer",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ business_name: "Agri Mart", city: "Pune" }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      3,
      "/api/v1/users/me",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ phone_number: "+919876543211" }),
      })
    );
  });

  it("normalizes 403 and 409 API failures cleanly", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ detail: "Requires a farmer account" }, 403)
    );
    await expect(usersApi.updateFarmerProfile({ farm_name: "Test" })).rejects.toMatchObject({
      status: 403,
      isForbidden: true,
      isRoleForbidden: true,
    });

    mockFetch.mockResolvedValueOnce(
      jsonResponse({ detail: "Phone number already in use" }, 409)
    );
    await expect(usersApi.updateProfile({ phone_number: "+919999999999" })).rejects.toMatchObject({
      status: 409,
      isConflict: true,
    });
  });
});

describe("ApiError normalization and helper getters", () => {
  it("exposes status predicates accurately", () => {
    expect(new ApiError(409, "Conflict").isConflict).toBe(true);
    expect(new ApiError(404, "Not found").isNotFound).toBe(true);
    expect(new ApiError(429, "Too many requests").isRateLimited).toBe(true);
    expect(new ApiError(403, "Account inactive", "User account is inactive").isAccountInactive).toBe(
      true
    );
    expect(new ApiError(400, "Inactive text in 400", "inactive").isAccountInactive).toBe(false);
    expect(new ApiError(403, "Denied", "account_blocked by compliance").isAccountSuspendedOrRestricted).toBe(
      true
    );
    expect(new ApiError(403, "Role denied", "Only buyer account allowed").isRoleForbidden).toBe(
      true
    );
  });

  it("builds fieldErrors dictionary safely and handles malformed entries", () => {
    const valid = new ApiError(422, "Validation failed", [
      { loc: ["body", "amount"], msg: "Must be > 0", type: "value_error" },
      { loc: [], msg: "Top-level error", type: "value_error" },
    ]);
    expect(valid.fieldErrors).toEqual({
      amount: ["Must be > 0"],
      general: ["Top-level error"],
    });

    const stringDetail = new ApiError(400, "Bad request", "Simple message");
    expect(stringDetail.fieldErrors).toEqual({});
  });
});

describe("SessionTokenStorage & tokenStorage provider", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    tokenStorage.setProvider(new InMemoryTokenStorage());
    tokenStorage.clearToken();
  });

  it("reads, stores, and removes token in window.sessionStorage", () => {
    const storage = new SessionTokenStorage("test_jwt_key");
    tokenStorage.setProvider(storage);

    expect(tokenStorage.getToken()).toBeNull();
    tokenStorage.setToken("jwt-abc-123");
    expect(window.sessionStorage.getItem("test_jwt_key")).toBe("jwt-abc-123");
    expect(tokenStorage.getToken()).toBe("jwt-abc-123");

    tokenStorage.clearToken();
    expect(tokenStorage.getToken()).toBeNull();
    expect(window.sessionStorage.getItem("test_jwt_key")).toBeNull();
  });

  it("falls back to in-memory storage when sessionStorage throws SecurityError", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("Blocked", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Blocked", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new DOMException("Blocked", "SecurityError");
    });

    const storage = new SessionTokenStorage("blocked_key");
    storage.setToken("fallback-secret-token");
    expect(storage.getToken()).toBe("fallback-secret-token");
    storage.clearToken();
    expect(storage.getToken()).toBeNull();
  });
});

describe("AUTH_EVENTS dispatching and listener cleanup", () => {
  it("dispatches unauthorized and forbidden custom events and stops notifying after removal", () => {
    const onUnauth = vi.fn();
    const onForbidden = vi.fn();

    window.addEventListener(AUTH_EVENTS.UNAUTHORIZED, onUnauth);
    window.addEventListener(AUTH_EVENTS.FORBIDDEN, onForbidden);

    dispatchUnauthorized({ status: 401, url: "/api/v1/orders", message: "Expired token" });
    dispatchForbidden({
      status: 403,
      url: "/api/v1/admin/users",
      message: "Administrator required",
      isRoleForbidden: true,
    });

    expect(onUnauth).toHaveBeenCalledTimes(1);
    expect((onUnauth.mock.calls[0][0] as CustomEvent).detail).toEqual({
      status: 401,
      url: "/api/v1/orders",
      message: "Expired token",
    });

    expect(onForbidden).toHaveBeenCalledTimes(1);
    expect((onForbidden.mock.calls[0][0] as CustomEvent).detail).toMatchObject({
      status: 403,
      isRoleForbidden: true,
    });

    window.removeEventListener(AUTH_EVENTS.UNAUTHORIZED, onUnauth);
    window.removeEventListener(AUTH_EVENTS.FORBIDDEN, onForbidden);

    dispatchUnauthorized({ status: 401, url: "/api/v1/orders", message: "Again" });
    dispatchForbidden({ status: 403, url: "/api/v1/admin/users", message: "Again" });

    expect(onUnauth).toHaveBeenCalledTimes(1);
    expect(onForbidden).toHaveBeenCalledTimes(1);
  });
});
