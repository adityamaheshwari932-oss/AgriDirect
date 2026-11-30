import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LandingPage } from "./pages/LandingPage";
import { RequireRole } from "./components/guards/RequireRole";
import { ProfilePage } from "./pages/ProfilePage";
import { PaymentHistoryModal } from "./components/payments/PaymentHistoryModal";
import { NotificationBell } from "./components/notifications/NotificationBell";
import { AuthImage } from "./components/ui/AuthMedia";
import { authStore } from "./store/authStore";
import { authApi } from "./api/auth";
import { apiClient } from "./api/client";
import { transportersApi } from "./api/transporters";
import { paymentsApi } from "./api/payments";
import { notificationsApi } from "./api/notifications";
import type { User } from "./types";

const makeTransporterUser = (accountStatus: "active" | "restricted" | "suspended" = "active"): User => ({
  id: "user-transporter-1",
  email: "fleet@agridirect.test",
  phone_number: "+919876543210",
  role: "transporter",
  verification_status: "verified",
  account_status: accountStatus,
  created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-01T10:00:00Z",
  transporter_profile: {
    id: "tp-1",
    business_name: "Kisan Rapid Fleet",
    contact_name: "Manoj Kulkarni",
    phone_number: "+919876543210",
    transport_type: "mini_truck",
    vehicle_capacity_kg: 2500,
    vehicle_registration_number: "MH-12-TR-4444",
    is_available: true,
    experience_years: 6,
    operating_states: "Maharashtra, Gujarat",
    bio: "Cold & dry agri corridor fleet",
    created_at: "2026-11-01T10:00:00Z",
    updated_at: "2026-11-01T10:00:00Z",
  },
});

const loginAs = async (user: User) => {
  vi.spyOn(authApi, "login").mockResolvedValueOnce({
    access_token: "mock-jwt-token",
    token_type: "bearer",
    user,
  });
  await authStore.login({ email: user.email, password: "Password123!" });
};

describe("Phase B2 INT-002 and INT-003 Frontend Integration", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    authStore.reset();
    if (!URL.createObjectURL) {
      URL.createObjectURL = vi.fn(() => "blob:mock-object-url");
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-object-url");
    }
    if (!URL.revokeObjectURL) {
      URL.revokeObjectURL = vi.fn();
    } else {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
    }
  });

  afterEach(() => {
    authStore.reset();
  });

  it("INT-002: LandingPage and RequireRole route transporters to /dashboard/transporter", async () => {
    const transporter = makeTransporterUser("active");
    await loginAs(transporter);

    render(
      <MemoryRouter initialEntries={["/"]}>
        <LandingPage />
      </MemoryRouter>
    );

    const links = screen.getAllByRole("link", { name: /Dashboard|Open Active Workspace/i });
    expect(links.length).toBeGreaterThanOrEqual(2);
    for (const link of links) {
      expect(link.getAttribute("href")).toBe("/dashboard/transporter");
    }

    render(
      <MemoryRouter initialEntries={["/dashboard/farmer"]}>
        <Routes>
          <Route
            path="/dashboard/farmer"
            element={
              <RequireRole allowedRoles={["farmer"]}>
                <div>Farmer Only</div>
              </RequireRole>
            }
          />
          <Route path="/dashboard/transporter" element={<div>Transporter Home</div>} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("Transporter Home")).toBeInTheDocument();
  });

  it("INT-002: ProfilePage displays and updates transporter profile via transportersApi", async () => {
    const transporter = makeTransporterUser("active");
    await loginAs(transporter);

    const updatedProfile = {
      id: "tp-1",
      user_id: transporter.id,
      business_name: "Sahyadri Agri Logistics",
      contact_name: "Manoj Kulkarni",
      phone_number: "+919876543210",
      transport_type: "refrigerated",
      vehicle_capacity_kg: 3000,
      vehicle_registration_number: "MH-12-TR-4444",
      is_available: true,
      experience_years: 6,
      operating_states: "Maharashtra",
      bio: "Updated cold chain fleet",
      verification_status: "verified",
      created_at: "2026-11-01T10:00:00Z",
      updated_at: "2026-11-29T10:00:00Z",
    };

    const updateSpy = vi
      .spyOn(transportersApi, "updateMyProfile")
      .mockResolvedValueOnce(updatedProfile);

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    expect(screen.getByText("Transportation Service Provider")).toBeInTheDocument();
    expect(screen.getByText("Kisan Rapid Fleet")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Edit Attributes/i }));

    const bizInput = screen.getByLabelText(/Transport Business Name/i);
    await user.clear(bizInput);
    await user.type(bizInput, "Sahyadri Agri Logistics");
    await user.click(screen.getByRole("button", { name: /Save Changes/i }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        expect.objectContaining({ business_name: "Sahyadri Agri Logistics" })
      );
      expect(screen.getByText("Sahyadri Agri Logistics")).toBeInTheDocument();
    });
  });

  it("INT-003: AuthImage and PaymentHistoryModal use authenticated downloadBlob instead of raw unauthenticated URLs", async () => {
    const blob = new Blob(["fake-png"], { type: "image/png" });
    const dlSpy = vi
      .spyOn(apiClient, "downloadBlob")
      .mockResolvedValue({ blob, mimeType: "image/png", filename: "proof.png" });
    const openSpy = vi.spyOn(window, "open").mockReturnValue({} as Window);

    const { unmount } = render(<AuthImage src="/api/v1/orders/ord-1/images/img-1" alt="Order doc" />);
    await waitFor(() => {
      expect(dlSpy).toHaveBeenCalledWith(
        "/orders/ord-1/images/img-1",
        expect.objectContaining({ signal: expect.any(AbortSignal) })
      );
      const img = screen.getByAltText("Order doc") as HTMLImageElement;
      expect(img.src).toBe("blob:mock-object-url");
    });
    unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-object-url");

    vi.spyOn(paymentsApi, "listOrderPayments").mockResolvedValueOnce({
      items: [
        {
          id: "pay-1",
          order_id: "ord-1",
          recorded_by_user_id: "buyer-1",
          amount: "1500.00",
          payment_method: "upi",
          payment_date: "2026-11-28",
          reference_number: "UTR12345",
          status: "recorded",
          has_proof: true,
          has_historical_acknowledgement: false,
          created_at: "2026-11-28T10:00:00Z",
          updated_at: "2026-11-28T10:00:00Z",
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });

    render(
      <PaymentHistoryModal
        isOpen={true}
        orderId="ord-1"
        orderNumber="ORD-20261128-0001"
        isFarmer={false}
        onClose={() => undefined}
      />
    );

    const viewProofBtn = await screen.findByRole("button", { name: /View Proof/i });
    await userEvent.click(viewProofBtn);

    await waitFor(() => {
      expect(dlSpy).toHaveBeenCalledWith(
        expect.stringContaining("/payments/pay-1/proof")
      );
    });
    openSpy.mockRestore();
  });

  it("INT-003: NotificationBell polls for restricted users and skips polling for suspended users", async () => {
    const unreadSpy = vi
      .spyOn(notificationsApi, "getUnreadCount")
      .mockResolvedValue({ unread_count: 2 });

    await loginAs(makeTransporterUser("restricted"));
    const { rerender } = render(
      <MemoryRouter>
        <NotificationBell />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(unreadSpy).toHaveBeenCalledTimes(1);
    });

    unreadSpy.mockClear();
    await loginAs(makeTransporterUser("suspended"));
    rerender(
      <MemoryRouter>
        <NotificationBell />
      </MemoryRouter>
    );
    expect(unreadSpy).not.toHaveBeenCalled();
  });
});
