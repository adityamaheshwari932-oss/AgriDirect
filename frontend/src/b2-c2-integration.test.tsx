import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ordersApi } from "./api/orders";
import { paymentsApi } from "./api/payments";
import { transportersApi } from "./api/transporters";
import { OrderDetailModal } from "./components/orders/OrderDetailModal";
import { OrdersPage } from "./pages/OrdersPage";
import { ProfilePage } from "./pages/ProfilePage";
import { authStore } from "./store/authStore";
import type { OrderDetail, OrderListItem } from "./types/orders";
import type { User } from "./types";

function makeTransporterUser(verificationStatus: "verified" | "pending" = "verified"): User {
  return {
    id: "transporter-user-1",
    email: "fleet@agridirect.test",
    role: "transporter",
    account_status: "active",
    verification_status: verificationStatus,
    phone_number: "+919876543210",
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-11-01T00:00:00Z",
    transporter_profile: {
      id: "tp-1",
      business_name: "Kisan Rapid Fleet",
      contact_name: "Manoj Kulkarni",
      phone_number: "+919876543210",
      transport_type: "mini_truck",
      vehicle_capacity_kg: 1500,
      vehicle_registration_number: "MH-12-TR-1111",
      is_available: true,
      experience_years: 4,
      operating_states: "Maharashtra",
      bio: "Cold chain logistics",
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
    },
  };
}

function makeAssignedOrderDetail(transportStatus = "assigned"): OrderDetail {
  return {
    id: "order-tp-1",
    order_number: "ORD-TP-1001",
    source_offer_id: "offer-1",
    buyer_id: "buyer-user-1",
    farmer_id: "farmer-user-1",
    total_amount: 12000,
    currency: "INR",
    status: "delivery_arranged",
    delivery_status: "arranged",
    transporter_id: "transporter-user-1",
    transport_status: transportStatus,
    delivery_method: "buyer_arranged_pickup",
    delivery_destination_address: "Pune APMC Gate 3",
    delivery_arranged_date: "2026-12-05",
    delivery_notes: "Dispatch at 06:00",
    cancellation_reason: null,
    cancelled_by_user_id: null,
    cancelled_at: null,
    completed_at: null,
    created_at: "2026-11-02T00:00:00Z",
    updated_at: "2026-11-02T00:00:00Z",
    items: [
      {
        id: "item-1",
        order_id: "order-tp-1",
        listing_id: "list-1",
        buyer_requirement_id: null,
        product_name: "Potatoes",
        quantity: 400,
        unit: "kg",
        unit_price: 30,
        subtotal: 12000,
        quality_grade: "A",
        status: "confirmed",
        created_at: "2026-11-02T00:00:00Z",
      },
    ],
    buyer: {
      id: "buyer-user-1",
      full_name: "Priya Sharma",
      email: "priya@buyer.test",
      business_name: "AgroCorp",
    },
    farmer: {
      id: "farmer-user-1",
      full_name: "Ramesh Patel",
      email: "ramesh@farmer.test",
      farm_name: "Patel Farms",
    },
    amendments: [],
  };
}

describe("INT-002 Transporter Order & Profile Integration", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    authStore.reset();
  });

  it("hides buyer/farmer commercial controls and triggers transport_status transitions for assigned transporter", async () => {
    authStore.setUser(makeTransporterUser("verified"));
    const order = makeAssignedOrderDetail("assigned");

    vi.spyOn(ordersApi, "getOrderDetail").mockResolvedValue(order);
    const listAmendmentsSpy = vi.spyOn(ordersApi, "listAmendments");
    const paymentSummarySpy = vi.spyOn(paymentsApi, "getOrderPaymentSummary");
    const coordSpy = vi
      .spyOn(transportersApi, "coordinateOrderTransport")
      .mockResolvedValue({
        order_id: order.id,
        order_number: order.order_number,
        transporter_id: "transporter-user-1",
        transporter_business_name: "Kisan Rapid Fleet",
        transporter_phone: "+919876543210",
        transport_status: "in_transit",
        delivery_notes: "Dispatch at 06:00\n[Transport Update]: Departed Sehore",
      });

    render(
      <MemoryRouter>
        <OrderDetailModal orderId={order.id} onClose={() => undefined} />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Transporter Dispatch & Transit Controls/i)).toBeInTheDocument();
    });

    // Must not fire forbidden/404 amendment or payment summary fetches for transporters
    expect(listAmendmentsSpy).not.toHaveBeenCalled();
    expect(paymentSummarySpy).not.toHaveBeenCalled();

    // Buyer/farmer-only commercial controls must remain hidden
    expect(screen.queryByText(/\+ Record Payment/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Payment History/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/\+ Propose Amendment/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Cancel Order/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Audit Ledger/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Message Counterparty/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Report$/i })).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.type(
      screen.getByPlaceholderText(/Optional dispatch or transit note/i),
      "Departed Sehore"
    );
    await user.click(screen.getByRole("button", { name: /Mark In Transit/i }));

    await waitFor(() => {
      expect(coordSpy).toHaveBeenCalledWith(order.id, {
        transport_status: "in_transit",
        delivery_notes: "Departed Sehore",
      });
      expect(screen.getByText(/Transport status updated to in transit/i)).toBeInTheDocument();
    });
  });

  it("renders hauling assignment label and transport status badge on OrdersPage for transporters", async () => {
    authStore.setUser(makeTransporterUser("verified"));
    const items: OrderListItem[] = [
      {
        id: "ord-hauling-1",
        order_number: "ORD-HAUL-99",
        source_offer_id: null,
        buyer_id: "b1",
        farmer_id: "f1",
        total_amount: 15000,
        currency: "INR",
        status: "delivery_arranged",
        delivery_status: "arranged",
        transporter_id: "transporter-user-1",
        transport_status: "in_transit",
        delivery_arranged_date: "2026-12-10",
        items_count: 2,
        created_at: "2026-11-05T00:00:00Z",
        updated_at: "2026-11-05T00:00:00Z",
      },
    ];
    vi.spyOn(ordersApi, "listOrders").mockResolvedValue({
      items,
      total: 1,
      page: 1,
      page_size: 10,
      total_pages: 1,
    });

    render(
      <MemoryRouter>
        <OrdersPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getAllByText("ORD-HAUL-99").length).toBeGreaterThan(0);
    });

    const rows = screen.getAllByRole("row");
    const row = rows.find((r) => within(r).queryByText("ORD-HAUL-99"));
    expect(row).toBeDefined();
    if (row) {
      expect(within(row).getByText(/Farmer ↔ Buyer Hauling/i)).toBeInTheDocument();
      expect(within(row).queryByText(/Verified Producer/i)).not.toBeInTheDocument();
      expect(within(row).getByText(/In Transit/i)).toBeInTheDocument();
    }
  });

  it("exposes transporter experience_years and sends null when clearing optional profile fields", async () => {
    const transporter = makeTransporterUser("verified");
    authStore.setUser(transporter);

    const updateSpy = vi
      .spyOn(transportersApi, "updateMyProfile")
      .mockResolvedValue({
        ...transporter.transporter_profile!,
        user_id: transporter.id,
        verification_status: "verified",
        experience_years: 9,
        operating_states: null,
        bio: null,
      });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    expect(screen.getByText(/4 years/i)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Edit Attributes/i }));

    const expInput = screen.getByLabelText(/Experience \(Years\)/i);
    await user.clear(expInput);
    await user.type(expInput, "9");

    const statesInput = screen.getByLabelText(/Operating States/i);
    await user.clear(statesInput);

    await user.click(screen.getByRole("button", { name: /Save Changes/i }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          experience_years: 9,
          operating_states: null,
        })
      );
      expect(screen.getByText(/9 years/i)).toBeInTheDocument();
    });
  });
});
