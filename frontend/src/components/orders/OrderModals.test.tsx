import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AmendmentProposalModal } from "./AmendmentProposalModal";
import { OrderCancelModal } from "./OrderCancelModal";
import { DeliveryArrangeModal } from "./DeliveryArrangeModal";
import { DeliveryAcknowledgeModal } from "./DeliveryAcknowledgeModal";
import { OrderDetailModal } from "./OrderDetailModal";
import { ordersApi } from "../../api/orders";
import { paymentsApi } from "../../api/payments";
import { transportersApi } from "../../api/transporters";
import { authStore } from "../../store/authStore";
import type { OrderDetail } from "../../types/orders";
import type { User } from "../../types";

const makeOrder = (overrides: Partial<OrderDetail> = {}): OrderDetail => ({
  id: "ord-100",
  order_number: "ORD-2026-100",
  source_offer_id: null,
  buyer_id: "buyer-1",
  farmer_id: "farmer-1",
  total_amount: 30000,
  currency: "INR",
  status: "confirmed",
  delivery_status: "not_arranged",
  delivery_method: "seller_dispatch",
  delivery_destination_address: null,
  delivery_arranged_date: null,
  delivery_notes: null,
  delivery_completion_marked_by_user_id: null,
  delivery_completion_marked_at: null,
  delivery_acknowledged_by_user_id: null,
  delivery_acknowledged_at: null,
  cancellation_reason: null,
  cancelled_by_user_id: null,
  cancelled_at: null,
  completed_at: null,
  created_at: "2026-11-10T10:00:00Z",
  updated_at: "2026-11-10T10:00:00Z",
  items: [
    {
      id: "item-1",
      order_id: "ord-100",
      listing_id: "list-1",
      buyer_requirement_id: null,
      product_name: "Sharbati Wheat",
      quantity: 1000,
      unit: "kg",
      unit_price: 30,
      subtotal: 30000,
      quality_grade: "A",
      status: "confirmed",
      created_at: "2026-11-10T10:00:00Z",
    },
  ],
  buyer: {
    id: "buyer-1",
    full_name: "Ananya Nair",
    email: "buyer@example.com",
    business_name: "Deccan Foods",
  },
  farmer: {
    id: "farmer-1",
    full_name: "Ramesh Verma",
    email: "farmer@example.com",
    farm_name: "Verma Farms",
  },
  amendments: [],
  ...overrides,
});

const farmerUser: User = {
  id: "farmer-1",
  email: "farmer@example.com",
  role: "farmer",
  verification_status: "verified",
  account_status: "active",
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
};

const buyerUser: User = {
  id: "buyer-1",
  email: "buyer@example.com",
  role: "buyer",
  verification_status: "verified",
  account_status: "active",
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
};

describe("Order Workflow Modals & Lifecycle Error Guarantees", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    authStore.reset();
  });

  afterEach(() => {
    authStore.reset();
  });

  describe("AmendmentProposalModal", () => {
    it("renders nothing when closed or order is null", () => {
      const { container } = render(
        <AmendmentProposalModal isOpen={false} order={makeOrder()} onClose={vi.fn()} onSuccess={vi.fn()} />
      );
      expect(container).toBeEmptyDOMElement();
    });

    it("validates justification length and positive values without submitting invalid data", async () => {
      const spy = vi.spyOn(ordersApi, "proposeAmendment");
      render(
        <AmendmentProposalModal isOpen={true} order={makeOrder()} onClose={vi.fn()} onSuccess={vi.fn()} />
      );

      fireEvent.change(screen.getByLabelText(/Commercial Justification/i), { target: { value: "ab" } });
      fireEvent.change(screen.getByLabelText(/New Proposed Quantity/i), { target: { value: "500" } });
      fireEvent.submit(screen.getByRole("button", { name: /Submit Amendment/i }).closest("form")!);

      expect(
        await screen.findByText(/Please provide a commercial justification with at least 3 characters/i)
      ).toBeInTheDocument();
      expect(spy).not.toHaveBeenCalled();

      // Switch to terms with short terms text
      await userEvent.click(screen.getByRole("button", { name: /Trade Terms/i }));
      fireEvent.change(screen.getByLabelText(/Commercial Justification/i), {
        target: { value: "Port congestion update" },
      });
      fireEvent.change(screen.getByLabelText(/New Logistics \/ Commercial Terms/i), {
        target: { value: "hi" },
      });
      fireEvent.submit(screen.getByRole("button", { name: /Submit Amendment/i }).closest("form")!);

      expect(await screen.findByText(/Please provide new terms with at least 3 characters/i)).toBeInTheDocument();
      expect(spy).not.toHaveBeenCalled();
    });

    it("submits quantity and delivery_date payloads, prevents double click during loading, and preserves modal on API failure", async () => {
      let resolveSubmit: (() => void) | null = null;
      const proposeSpy = vi
        .spyOn(ordersApi, "proposeAmendment")
        .mockImplementationOnce(
          () =>
            new Promise((resolve) => {
              resolveSubmit = () =>
                resolve({
                  id: "amd-1",
                  order_id: "ord-100",
                  proposed_by_user_id: "buyer-1",
                  amendment_type: "quantity",
                  old_value: "1000",
                  new_value: "800",
                  justification: "Truck capacity revised",
                  buyer_confirmed: true,
                  farmer_confirmed: false,
                  status: "proposed",
                  effective_at: null,
                  created_at: "2026-11-11T00:00:00Z",
                  updated_at: "2026-11-11T00:00:00Z",
                });
            })
        );

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      const { unmount } = render(
        <AmendmentProposalModal isOpen={true} order={makeOrder()} onClose={onClose} onSuccess={onSuccess} />
      );

      const user = userEvent.setup();
      await user.type(screen.getByLabelText(/New Proposed Quantity/i), "800");
      await user.type(screen.getByLabelText(/Commercial Justification/i), "Truck capacity revised");

      const submitBtn = screen.getByRole("button", { name: /Submit Amendment/i });
      await user.click(submitBtn);

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Submitting Proposal/i })).toBeDisabled();
      });
      expect(proposeSpy).toHaveBeenCalledTimes(1);
      expect(proposeSpy).toHaveBeenCalledWith("ord-100", {
        amendment_type: "quantity",
        justification: "Truck capacity revised",
        order_item_id: "item-1",
        new_quantity: 800,
      });

      resolveSubmit!();
      await waitFor(() => {
        expect(onSuccess).toHaveBeenCalledTimes(1);
        expect(onClose).toHaveBeenCalledTimes(1);
      });
      unmount();

      // Failure path: API rejects -> error rendered, onSuccess NOT called, modal stays open
      const failOnSuccess = vi.fn();
      const failOnClose = vi.fn();
      proposeSpy.mockRejectedValueOnce(new Error("Cannot amend order after delivery arranged"));

      render(
        <AmendmentProposalModal isOpen={true} order={makeOrder()} onClose={failOnClose} onSuccess={failOnSuccess} />
      );

      fireEvent.click(screen.getByRole("button", { name: /Delivery Date/i }));
      fireEvent.change(screen.getByLabelText(/New Proposed Delivery Date/i), {
        target: { value: "2026-12-20" },
      });
      fireEvent.change(screen.getByLabelText(/Commercial Justification/i), {
        target: { value: "Seasonal highway closure" },
      });
      fireEvent.submit(screen.getByRole("button", { name: /Submit Amendment/i }).closest("form")!);

      expect(await screen.findByText(/Cannot amend order after delivery arranged/i)).toBeInTheDocument();
      expect(failOnSuccess).not.toHaveBeenCalled();
      expect(failOnClose).not.toHaveBeenCalled();
    });
  });

  describe("OrderCancelModal", () => {
    it("rejects empty or whitespace-only cancellation reason", async () => {
      const spy = vi.spyOn(ordersApi, "cancelOrder");
      render(
        <OrderCancelModal isOpen={true} order={makeOrder()} onClose={vi.fn()} onSuccess={vi.fn()} />
      );

      fireEvent.change(screen.getByLabelText(/Cancellation Reason/i), { target: { value: "   " } });
      fireEvent.submit(screen.getByRole("button", { name: /Confirm Cancellation/i }).closest("form")!);

      expect(
        await screen.findByText(/A cancellation reason is required for audited commercial records/i)
      ).toBeInTheDocument();
      expect(spy).not.toHaveBeenCalled();
    });

    it("submits trimmed reason, disables controls during request, and handles API failure without false success", async () => {
      const updatedOrder = makeOrder({ status: "cancelled", cancellation_reason: "Flood blocked bridge" });
      let resolveCancel: (() => void) | null = null;
      const cancelSpy = vi
        .spyOn(ordersApi, "cancelOrder")
        .mockImplementationOnce(
          () =>
            new Promise((resolve) => {
              resolveCancel = () => resolve(updatedOrder);
            })
        );

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      const { rerender } = render(
        <OrderCancelModal isOpen={true} order={makeOrder()} onClose={onClose} onSuccess={onSuccess} />
      );

      const user = userEvent.setup();
      await user.type(screen.getByLabelText(/Cancellation Reason/i), "  Flood blocked bridge  ");
      await user.click(screen.getByRole("button", { name: /Confirm Cancellation/i }));

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Cancelling/i })).toBeDisabled();
      });
      expect(cancelSpy).toHaveBeenCalledWith("ord-100", { reason: "Flood blocked bridge" });

      resolveCancel!();
      await waitFor(() => {
        expect(onSuccess).toHaveBeenCalledWith(updatedOrder);
        expect(onClose).toHaveBeenCalled();
      });

      // Failure case must not mark order cancelled or call onSuccess
      cancelSpy.mockRejectedValueOnce(new Error("Cannot cancel an order with acknowledged payment"));
      const failSuccess = vi.fn();
      const failClose = vi.fn();
      rerender(
        <OrderCancelModal isOpen={true} order={makeOrder()} onClose={failClose} onSuccess={failSuccess} />
      );

      await user.click(screen.getByRole("button", { name: /Confirm Cancellation/i }));
      expect(
        await screen.findByText(/Cannot cancel an order with acknowledged payment/i)
      ).toBeInTheDocument();
      expect(failSuccess).not.toHaveBeenCalled();
      expect(failClose).not.toHaveBeenCalled();
    });
  });

  describe("DeliveryArrangeModal", () => {
    it("validates required address and date, submits valid payload with null empty notes, and handles errors", async () => {
      const arrangeSpy = vi.spyOn(ordersApi, "arrangeDelivery");
      const arrangedOrder = makeOrder({
        status: "delivery_arranged",
        delivery_status: "arranged",
        delivery_destination_address: "APMC Vashi",
        delivery_arranged_date: "2026-12-15",
      });
      arrangeSpy.mockResolvedValueOnce(arrangedOrder);

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      const { unmount } = render(
        <DeliveryArrangeModal isOpen={true} order={makeOrder()} onClose={onClose} onSuccess={onSuccess} />
      );

      const form = screen.getByRole("button", { name: /Confirm Logistics/i }).closest("form")!;
      fireEvent.submit(form);
      expect(await screen.findByText(/Delivery destination address is required/i)).toBeInTheDocument();
      expect(arrangeSpy).not.toHaveBeenCalled();

      fireEvent.change(screen.getByLabelText(/Physical Destination Address/i), {
        target: { value: "  APMC Vashi Gate 2  " },
      });
      fireEvent.submit(form);
      expect(await screen.findByText(/Scheduled delivery or pickup date is required/i)).toBeInTheDocument();
      expect(arrangeSpy).not.toHaveBeenCalled();

      fireEvent.change(screen.getByLabelText(/Logistics Method/i), {
        target: { value: "third_party_transport" },
      });
      fireEvent.change(screen.getByLabelText(/Scheduled Date/i), {
        target: { value: "2026-12-15" },
      });
      fireEvent.submit(form);

      await waitFor(() => {
        expect(arrangeSpy).toHaveBeenCalledWith("ord-100", {
          delivery_method: "third_party_transport",
          delivery_destination_address: "APMC Vashi Gate 2",
          delivery_arranged_date: "2026-12-15",
          delivery_notes: null,
        });
        expect(onSuccess).toHaveBeenCalledWith(arrangedOrder);
        expect(onClose).toHaveBeenCalled();
      });
      unmount();

      // API failure leaves error visible and avoids onSuccess
      arrangeSpy.mockRejectedValueOnce(new Error("Order must be confirmed before arranging delivery"));
      const failSuccess = vi.fn();
      render(
        <DeliveryArrangeModal isOpen={true} order={makeOrder()} onClose={vi.fn()} onSuccess={failSuccess} />
      );
      fireEvent.change(screen.getByLabelText(/Physical Destination Address/i), {
        target: { value: "Pune Yard" },
      });
      fireEvent.change(screen.getByLabelText(/Scheduled Date/i), {
        target: { value: "2026-12-18" },
      });
      fireEvent.submit(screen.getByRole("button", { name: /Confirm Logistics/i }).closest("form")!);

      expect(
        await screen.findByText(/Order must be confirmed before arranging delivery/i)
      ).toBeInTheDocument();
      expect(failSuccess).not.toHaveBeenCalled();
    });
  });

  describe("DeliveryAcknowledgeModal", () => {
    it("sends inspection notes, shows loading state, and displays API errors without calling onSuccess", async () => {
      const completedOrder = makeOrder({ status: "completed", delivery_status: "completed" });
      const ackSpy = vi.spyOn(ordersApi, "acknowledgeDelivery").mockResolvedValueOnce(completedOrder);

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      render(
        <DeliveryAcknowledgeModal
          isOpen={true}
          order={makeOrder({ delivery_status: "completion_marked" })}
          onClose={onClose}
          onSuccess={onSuccess}
        />
      );

      const user = userEvent.setup();
      await user.type(screen.getByLabelText(/Inspection Notes/i), "  Weights verified  ");
      await user.click(screen.getByRole("button", { name: /Acknowledge & Complete/i }));

      await waitFor(() => {
        expect(ackSpy).toHaveBeenCalledWith("ord-100", { notes: "Weights verified" });
        expect(onSuccess).toHaveBeenCalledWith(completedOrder);
        expect(onClose).toHaveBeenCalled();
      });

      ackSpy.mockRejectedValueOnce(new Error("409 Counterparty confirmation required"));
      const failSuccess = vi.fn();
      render(
        <DeliveryAcknowledgeModal
          isOpen={true}
          order={makeOrder({ delivery_status: "completion_marked" })}
          onClose={vi.fn()}
          onSuccess={failSuccess}
        />
      );
      await user.click(screen.getAllByRole("button", { name: /Acknowledge & Complete/i })[1]);
      expect(await screen.findByText(/409 Counterparty confirmation required/i)).toBeInTheDocument();
      expect(failSuccess).not.toHaveBeenCalled();
    });
  });

  describe("OrderDetailModal permission and error-state consistency", () => {
    beforeEach(() => {
      vi.spyOn(ordersApi, "listAmendments").mockResolvedValue({ items: [], total: 0 });
      vi.spyOn(paymentsApi, "getOrderPaymentSummary").mockResolvedValue({
        order_id: "ord-100",
        order_total: "30000",
        total_recorded: "0",
        total_acknowledged: "0",
        total_disputed: "0",
        unacknowledged_amount: "0",
        remaining_acknowledged_balance: "30000",
        remaining_payable_amount: "30000",
        max_available_for_new_payment: "30000",
        settlement_status: "unpaid",
        records_count: 0,
      });
      vi.spyOn(transportersApi, "listConnectionRequests").mockResolvedValue({ total: 0, items: [] });
      vi.spyOn(transportersApi, "discoverTransporters").mockResolvedValue({ total: 0, items: [] });
    });

    it("does NOT imply order confirmation when confirmOrder fails and restricts Confirm button from buyers", async () => {
      const pendingOrder = makeOrder({ status: "pending" });
      vi.spyOn(ordersApi, "getOrderDetail").mockResolvedValue(pendingOrder);
      vi.spyOn(ordersApi, "confirmOrder").mockRejectedValueOnce(
        new Error("Farmer verification expired")
      );

      // Buyer cannot confirm pending order
      authStore.setUser(buyerUser);
      const { unmount } = render(
        <MemoryRouter>
          <OrderDetailModal orderId="ord-100" onClose={vi.fn()} />
        </MemoryRouter>
      );
      await waitFor(() => expect(screen.getByText(/ORD-2026-100/)).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: /Confirm Order/i })).not.toBeInTheDocument();
      // Buyer CAN see Record Payment
      expect(screen.getByRole("button", { name: /\+ Record Payment/i })).toBeInTheDocument();
      unmount();

      // Farmer sees Confirm Order, does NOT see Record Payment, and error preserves pending status
      authStore.setUser(farmerUser);
      render(
        <MemoryRouter>
          <OrderDetailModal orderId="ord-100" onClose={vi.fn()} />
        </MemoryRouter>
      );
      await waitFor(() => expect(screen.getByRole("button", { name: /Confirm Order/i })).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: /\+ Record Payment/i })).not.toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: /Confirm Order/i }));
      expect(await screen.findByText(/Farmer verification expired/i)).toBeInTheDocument();
      expect(screen.queryByText(/Commercial order confirmed successfully/i)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Confirm Order/i })).toBeInTheDocument();
    });
  });
});
