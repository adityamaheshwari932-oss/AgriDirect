import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { ApiError } from "./errors";
import { InMemoryTokenStorage, tokenStorage } from "./tokenStorage";
import { TransportersApi } from "./transporters";

describe("TransportersApi", () => {
  let mockFetch: ReturnType<typeof vi.fn>;
  let api: TransportersApi;

  beforeEach(() => {
    const storage = new InMemoryTokenStorage();
    storage.setToken("transporter-jwt");
    tokenStorage.setProvider(storage);

    mockFetch = vi.fn();
    vi.stubGlobal("fetch", mockFetch);

    api = new TransportersApi(new ApiClient("/api/v1"));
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

  it("calls profile and service-area CRUD endpoints with auth headers", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ id: "tp-1", business_name: "Deccan Haulage" }))
      .mockResolvedValueOnce(jsonResponse({ id: "tp-1", is_available: false }))
      .mockResolvedValueOnce(jsonResponse([{ id: "sa-1", state: "Maharashtra", district: "Pune" }]))
      .mockResolvedValueOnce(jsonResponse({ id: "sa-2", state: "Gujarat", district: "Surat" }, 201))
      .mockResolvedValueOnce(jsonResponse({ id: "sa-2", is_active: false }))
      .mockResolvedValueOnce(jsonResponse({ status: "ok", message: "Deleted" }));

    const profile = await api.getMyProfile();
    expect(profile.business_name).toBe("Deccan Haulage");

    await api.updateMyProfile({ is_available: false, operating_states: null });
    await api.getServiceAreas();
    await api.addServiceArea({
      state: "Gujarat",
      district: "Surat",
      coverage_type: "both",
    });
    await api.updateServiceArea("sa-2", { is_active: false });
    const delRes = await api.deleteServiceArea("sa-2");
    expect(delRes.status).toBe("ok");

    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/api/v1/transporters/me",
      expect.objectContaining({ method: "GET" })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "/api/v1/transporters/me",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ is_available: false, operating_states: null }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      4,
      "/api/v1/transporters/service-areas",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ state: "Gujarat", district: "Surat", coverage_type: "both" }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      5,
      "/api/v1/transporters/service-areas/sa-2",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ is_active: false }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      6,
      "/api/v1/transporters/service-areas/sa-2",
      expect.objectContaining({ method: "DELETE" })
    );

    const authHeader = (mockFetch.mock.calls[0][1].headers as Headers).get("Authorization");
    expect(authHeader).toBe("Bearer transporter-jwt");
  });

  it("constructs discoverTransporters query parameters and omits empty params", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ total: 0, items: [] }))
      .mockResolvedValueOnce(jsonResponse({ total: 1, items: [{ id: "tp-1" }] }));

    await api.discoverTransporters();
    await api.discoverTransporters({
      pickup_state: "Maharashtra",
      pickup_district: "Nashik",
      delivery_state: "Karnataka",
      delivery_district: "Belagavi",
      transport_type: "refrigerated",
      min_capacity_kg: 3000,
      only_available: true,
      page: 2,
      page_size: 12,
    });

    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/api/v1/transporters/discover",
      expect.objectContaining({ method: "GET" })
    );

    const secondUrl = mockFetch.mock.calls[1][0] as string;
    const parsed = new URL(secondUrl, "http://localhost");
    expect(parsed.pathname).toBe("/api/v1/transporters/discover");
    expect(parsed.searchParams.get("pickup_state")).toBe("Maharashtra");
    expect(parsed.searchParams.get("pickup_district")).toBe("Nashik");
    expect(parsed.searchParams.get("delivery_state")).toBe("Karnataka");
    expect(parsed.searchParams.get("delivery_district")).toBe("Belagavi");
    expect(parsed.searchParams.get("transport_type")).toBe("refrigerated");
    expect(parsed.searchParams.get("min_capacity_kg")).toBe("3000");
    expect(parsed.searchParams.get("only_available")).toBe("true");
    expect(parsed.searchParams.get("page")).toBe("2");
    expect(parsed.searchParams.get("page_size")).toBe("12");
  });

  it("calls public detail and coordinateOrderTransport endpoints", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ id: "tp-9", business_name: "AgriMove" }))
      .mockResolvedValueOnce(
        jsonResponse({
          order_id: "ord-1",
          order_number: "ORD-1",
          transporter_id: "u-tp",
          transporter_business_name: "AgriMove",
          transporter_phone: "+919000000000",
          transport_status: "delivered",
          delivery_notes: "Unloaded at dock",
        })
      );

    await api.getTransporterById("tp-9");
    const coord = await api.coordinateOrderTransport("ord-1", {
      transport_status: "delivered",
      delivery_notes: "Unloaded at dock",
    });

    expect(coord.transport_status).toBe("delivered");
    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/api/v1/transporters/tp-9",
      expect.objectContaining({ method: "GET" })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "/api/v1/orders/ord-1/transport-coordination",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          transport_status: "delivered",
          delivery_notes: "Unloaded at dock",
        }),
      })
    );
  });

  it("handles full bilateral connection request lifecycle endpoints", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ id: "req-1", status: "pending" }, 201))
      .mockResolvedValueOnce(jsonResponse({ total: 1, items: [{ id: "req-1" }] }))
      .mockResolvedValueOnce(jsonResponse({ id: "req-1", status: "pending" }))
      .mockResolvedValueOnce(jsonResponse({ id: "req-1", status: "transporter_accepted" }))
      .mockResolvedValueOnce(jsonResponse({ id: "req-2", status: "declined" }))
      .mockResolvedValueOnce(jsonResponse({ id: "req-3", status: "cancelled" }))
      .mockResolvedValueOnce(jsonResponse({ id: "req-1", status: "counterparty_approved" }))
      .mockResolvedValueOnce(jsonResponse({ id: "req-4", status: "counterparty_rejected" }));

    await api.createConnectionRequest({ transporter_user_id: "tp-user-1", order_id: "ord-1" });
    await api.listConnectionRequests({ status: "pending", order_id: "ord-1", page: 1, page_size: 10 });
    await api.getConnectionRequest("req-1");
    await api.acceptConnectionRequest("req-1", { response_notes: "Ready at 06:00" });
    await api.declineConnectionRequest("req-2", { rejection_reason: "Booked out" });
    await api.cancelConnectionRequest("req-3");
    await api.approveConnectionRequest("req-1");
    await api.rejectConnectionRequest("req-4", { counterparty_rejection_reason: "Use other hauler" });

    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/api/v1/transporters/connection-requests",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ transporter_user_id: "tp-user-1", order_id: "ord-1" }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "/api/v1/transporters/connection-requests?status=pending&order_id=ord-1&page=1&page_size=10",
      expect.objectContaining({ method: "GET" })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      4,
      "/api/v1/transporters/connection-requests/req-1/accept",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ response_notes: "Ready at 06:00" }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      5,
      "/api/v1/transporters/connection-requests/req-2/decline",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ rejection_reason: "Booked out" }),
      })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      6,
      "/api/v1/transporters/connection-requests/req-3/cancel",
      expect.objectContaining({ method: "POST" })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      7,
      "/api/v1/transporters/connection-requests/req-1/approve",
      expect.objectContaining({ method: "POST", body: JSON.stringify({}) })
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      8,
      "/api/v1/transporters/connection-requests/req-4/reject",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ counterparty_rejection_reason: "Use other hauler" }),
      })
    );
  });

  it("propagates ApiError on 409 conflict and 403 unauthorized responses", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ detail: "Active connection request already exists for this order" }, 409)
    );

    await expect(
      api.createConnectionRequest({ transporter_user_id: "tp-1", order_id: "ord-1" })
    ).rejects.toMatchObject({
      status: 409,
      isConflict: true,
      message: "Active connection request already exists for this order",
    });

    mockFetch.mockResolvedValueOnce(
      jsonResponse({ detail: "Only verified transporters may coordinate transport" }, 403)
    );

    await expect(
      api.coordinateOrderTransport("ord-1", { transport_status: "in_transit" })
    ).rejects.toBeInstanceOf(ApiError);
  });
});
