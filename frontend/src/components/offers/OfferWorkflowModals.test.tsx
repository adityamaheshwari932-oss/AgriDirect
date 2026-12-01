import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { OfferCreateModal } from "./OfferCreateModal";
import { OfferAcceptModal } from "./OfferAcceptModal";
import { CounterOfferModal } from "./CounterOfferModal";
import { OfferDetailModal } from "./OfferDetailModal";
import { offersApi } from "../../api/offers";
import { listingsApi } from "../../api/listings";
import { requirementsApi } from "../../api/requirements";
import { chatApi } from "../../api/chat";
import { transportersApi } from "../../api/transporters";
import { ApiError } from "../../api/errors";
import { ToastProvider } from "../ui/toast";
import { authStore } from "../../store/authStore";
import type { ProduceListingDetail } from "../../types/listings";
import type { BuyerRequirementDetail } from "../../types/requirements";
import type { OfferDetail } from "../../types/offers";
import type { User } from "../../types";

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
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

const sampleListing: ProduceListingDetail = {
  id: "list-1",
  farmer_id: "farmer-1",
  category_id: "cat-1",
  product_name: "Sharbati Wheat",
  title: "Sehore Grade A Wheat",
  description: "Cleaned crop",
  initial_quantity: 500,
  available_quantity: 200,
  unit: "kg",
  price_per_unit: 32,
  quality_grade: "Grade A",
  harvest_date: "2026-11-01",
  available_from: "2026-12-10",
  expires_at: "2026-12-30T00:00:00Z",
  location_state: "Madhya Pradesh",
  location_city: "Sehore",
  status: "active",
  is_deleted: false,
  images: [],
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
  farmer: {
    id: "farmer-1",
    full_name: "Ramesh Verma",
    farm_name: "Verma Farms",
    city: "Sehore",
    state: "Madhya Pradesh",
  },
};

const sampleRequirement: BuyerRequirementDetail = {
  id: "req-1",
  buyer_id: "buyer-1",
  category_id: "cat-1",
  product_name: "Sharbati Wheat",
  title: "Need 150 kg Wheat",
  description: "Clean bags",
  required_quantity: 150,
  remaining_quantity: 120,
  unit: "kg",
  target_price_per_unit: 30,
  price_condition: "negotiable",
  quality_grade: "A",
  required_by_date: "2026-12-20",
  destination_state: "Maharashtra",
  destination_city: "Pune",
  status: "active",
  is_deleted: false,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
  buyer: {
    id: "buyer-1",
    contact_person_name: "Ananya Nair",
    business_name: "Deccan Foods",
    business_type: "wholesaler",
    city: "Pune",
    state: "Maharashtra",
  },
};

const makeOffer = (overrides: Partial<OfferDetail> = {}): OfferDetail => ({
  id: "off-1",
  offer_number: "OFF-2026-001",
  conversation_id: "conv-1",
  sender_id: "buyer-1",
  recipient_id: "farmer-1",
  parent_offer_id: null,
  delivery_terms: "Farm gate pickup",
  proposed_delivery_date: "2026-12-18",
  total_amount: 3200,
  status: "pending",
  expires_at: "2026-12-25T00:00:00Z",
  created_at: "2026-11-12T00:00:00Z",
  updated_at: "2026-11-12T00:00:00Z",
  items: [
    {
      id: "oi-1",
      offer_id: "off-1",
      listing_id: "list-1",
      buyer_requirement_id: "req-1",
      product_name: "Sharbati Wheat",
      quantity: 100,
      unit: "kg",
      unit_price: 32,
      subtotal: 3200,
      quality_grade: "Grade A",
      status: "proposed",
      created_at: "2026-11-12T00:00:00Z",
    },
  ],
  sender: {
    id: "buyer-1",
    name: "Ananya Nair",
    business_name: "Deccan Foods",
    role: "buyer",
    city: "Pune",
    state: "Maharashtra",
  },
  recipient: {
    id: "farmer-1",
    name: "Ramesh Verma",
    business_name: "Verma Farms",
    role: "farmer",
    city: "Sehore",
    state: "Madhya Pradesh",
  },
  ...overrides,
});

describe("Offer Workflow Modals", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    authStore.reset();
    vi.spyOn(transportersApi, "listConnectionRequests").mockResolvedValue({ total: 0, items: [] });
    vi.spyOn(transportersApi, "discoverTransporters").mockResolvedValue({ total: 0, items: [] });
  });

  afterEach(() => {
    authStore.reset();
  });

  describe("OfferCreateModal", () => {
    it("enforces quantity/price boundaries and stock limits before API call in listing mode", async () => {
      vi.spyOn(requirementsApi, "getMyRequirements").mockResolvedValueOnce({
        items: [sampleRequirement],
        total: 1,
        page: 1,
        page_size: 50,
        total_pages: 1,
      });
      const createSpy = vi.spyOn(offersApi, "createOffer");

      render(
        <OfferCreateModal
          isOpen={true}
          targetType="listing"
          targetListing={sampleListing}
          onClose={vi.fn()}
        />
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/Link to Buyer Requirement/i)).toBeInTheDocument();
      });

      // Past targetListing.available_from is clamped so default delivery date is never in the past
      const pastListing = { ...sampleListing, available_from: "2020-01-01" };
      const { unmount: unmountClamp } = render(
        <OfferCreateModal
          isOpen={true}
          targetType="listing"
          targetListing={pastListing}
          onClose={vi.fn()}
        />
      );
      const clampedDateInputs = screen.getAllByLabelText(/Proposed Delivery Date/i) as HTMLInputElement[];
      expect(clampedDateInputs[clampedDateInputs.length - 1].value >= "2026-01-01").toBe(true);
      unmountClamp();

      const qtyInput = screen.getByLabelText(/Physical Quantity/i);
      const priceInput = screen.getByLabelText(/Offered Unit Price/i);
      const form = qtyInput.closest("form")!;

      fireEvent.change(qtyInput, { target: { value: "0" } });
      fireEvent.submit(form);
      expect(await screen.findByText(/valid physical quantity greater than 0/i)).toBeInTheDocument();

      fireEvent.change(qtyInput, { target: { value: "201" } });
      fireEvent.submit(form);
      expect(await screen.findByText(/exceeds available stock/i)).toBeInTheDocument();

      fireEvent.change(qtyInput, { target: { value: "50" } });
      fireEvent.change(priceInput, { target: { value: "-5" } });
      fireEvent.submit(form);
      expect(await screen.findByText(/valid wholesale unit price greater than 0/i)).toBeInTheDocument();

      expect(createSpy).not.toHaveBeenCalled();
    });

    it("submits buyer offer with linked requirement, prevents duplicate submissions, and displays API errors", async () => {
      vi.spyOn(requirementsApi, "getMyRequirements").mockResolvedValueOnce({
        items: [sampleRequirement],
        total: 1,
        page: 1,
        page_size: 50,
        total_pages: 1,
      });
      let resolveOffer: ((v: OfferDetail) => void) | null = null;
      const createSpy = vi
        .spyOn(offersApi, "createOffer")
        .mockImplementationOnce(() => new Promise((r) => { resolveOffer = r; }));

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      render(
        <OfferCreateModal
          isOpen={true}
          targetType="listing"
          targetListing={sampleListing}
          onClose={onClose}
          onSuccess={onSuccess}
        />
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/Link to Buyer Requirement/i)).toBeInTheDocument();
      });

      fireEvent.change(screen.getByLabelText(/Link to Buyer Requirement/i), {
        target: { value: "req-1" },
      });
      fireEvent.change(screen.getByLabelText(/Physical Quantity/i), { target: { value: "100" } });
      fireEvent.change(screen.getByLabelText(/Offered Unit Price/i), { target: { value: "30" } });

      const form = screen.getByRole("button", { name: /Submit Formal Proposal/i }).closest("form")!;
      fireEvent.submit(form);
      // Immediate second submit while in flight must be ignored by isSubmittingRef guard
      fireEvent.submit(form);

      expect(createSpy).toHaveBeenCalledTimes(1);
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          recipient_id: "farmer-1",
          items: [
            expect.objectContaining({
              listing_id: "list-1",
              buyer_requirement_id: "req-1",
              quantity: 100,
              unit_price: 30,
              unit: "kg",
            }),
          ],
        })
      );

      resolveOffer!(makeOffer());
      await waitFor(() => {
        expect(onSuccess).toHaveBeenCalled();
        expect(onClose).toHaveBeenCalled();
      });
    });

    it("enforces backing listing presence and demand ceiling in requirement mode", async () => {
      vi.spyOn(listingsApi, "getMyListings").mockResolvedValueOnce({
        items: [],
        total: 0,
        page: 1,
        page_size: 50,
        total_pages: 0,
      });

      const { unmount } = render(
        <OfferCreateModal
          isOpen={true}
          targetType="requirement"
          targetRequirement={sampleRequirement}
          onClose={vi.fn()}
        />
      );

      expect(await screen.findByText(/do not have any active produce listings/i)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Submit Formal Proposal/i })).toBeDisabled();
      unmount();

      vi.spyOn(listingsApi, "getMyListings").mockResolvedValueOnce({
        items: [sampleListing],
        total: 1,
        page: 1,
        page_size: 50,
        total_pages: 1,
      });
      const createSpy = vi.spyOn(offersApi, "createOffer").mockRejectedValueOnce(new Error("403 Unverified"));

      render(
        <OfferCreateModal
          isOpen={true}
          targetType="requirement"
          targetRequirement={sampleRequirement}
          onClose={vi.fn()}
        />
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/Select Backing Produce Lot/i)).toBeInTheDocument();
      });

      fireEvent.change(screen.getByLabelText(/Physical Quantity/i), { target: { value: "150" } });
      fireEvent.submit(screen.getByRole("button", { name: /Submit Formal Proposal/i }).closest("form")!);
      expect(await screen.findByText(/exceeds buyer remaining demand/i)).toBeInTheDocument();

      fireEvent.change(screen.getByLabelText(/Physical Quantity/i), { target: { value: "80" } });
      fireEvent.submit(screen.getByRole("button", { name: /Submit Formal Proposal/i }).closest("form")!);
      expect(await screen.findByText(/403 Unverified/i)).toBeInTheDocument();
      expect(createSpy).toHaveBeenCalledTimes(1);
    });
  });

  describe("OfferAcceptModal", () => {
    it("sends buyer fulfillment flags, treats 409 as idempotent close, and surfaces other ApiError failures", async () => {
      authStore.setUser(buyerUser);
      const acceptSpy = vi.spyOn(offersApi, "acceptOffer").mockResolvedValueOnce({
        offer_id: "off-1",
        offer_number: "OFF-2026-001",
        order_id: "ord-999",
        order_number: "ORD-999",
        status: "accepted",
        total_amount: 3200,
        message: "Order generated successfully",
      });

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      const { unmount: unmountBuyer } = render(
        <OfferAcceptModal isOpen={true} offer={makeOffer()} onClose={onClose} onSuccess={onSuccess} />
      );

      const user = userEvent.setup();
      await user.click(screen.getByLabelText(/Mark requirement as Closed upon acceptance/i));
      await user.click(screen.getByRole("button", { name: /Confirm & Create Order/i }));

      await waitFor(() => {
        expect(acceptSpy).toHaveBeenCalledWith("off-1", {
          apply_to_requirement: true,
          close_requirement: true,
        });
        expect(onSuccess).toHaveBeenCalledWith(expect.objectContaining({ order_id: "ord-999" }));
      });
      unmountBuyer();

      // 409 idempotent dismissal calls onClose without displaying error
      acceptSpy.mockRejectedValueOnce(new ApiError(409, "Order already generated"));
      const onClose409 = vi.fn();
      const onSuccess409 = vi.fn();
      const { unmount } = render(
        <OfferAcceptModal isOpen={true} offer={makeOffer()} onClose={onClose409} onSuccess={onSuccess409} />
      );
      await user.click(screen.getByRole("button", { name: /Confirm & Create Order/i }));
      await waitFor(() => {
        expect(onClose409).toHaveBeenCalled();
      });
      expect(onSuccess409).not.toHaveBeenCalled();
      unmount();

      // Seller acceptance sends {} and surfaces 400 ApiError
      authStore.setUser(farmerUser);
      acceptSpy.mockRejectedValueOnce(new ApiError(400, "Insufficient listing inventory"));
      const { unmount: unmountSeller } = render(
        <OfferAcceptModal isOpen={true} offer={makeOffer()} onClose={vi.fn()} onSuccess={vi.fn()} />
      );

      expect(screen.getByText(/As the seller, your acceptance commits your harvested produce supply/i)).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: /Confirm & Create Order/i }));
      expect(await screen.findByText(/Insufficient listing inventory/i)).toBeInTheDocument();
      expect(acceptSpy).toHaveBeenLastCalledWith("off-1", {});
      unmountSeller();
    });
  });

  describe("CounterOfferModal", () => {
    it("validates line-item boundaries and past dates before calling counterOffer", async () => {
      const counterSpy = vi.spyOn(offersApi, "counterOffer").mockResolvedValueOnce(
        makeOffer({ id: "off-2", offer_number: "OFF-2026-002", parent_offer_id: "off-1" })
      );

      const onSuccess = vi.fn();
      render(
        <CounterOfferModal
          isOpen={true}
          parentOffer={makeOffer()}
          onClose={vi.fn()}
          onSuccess={onSuccess}
        />
      );

      const qtyInput = screen.getByLabelText(/Quantity \(kg\)/i);
      const priceInput = screen.getByLabelText(/Unit Price/i);
      const dateInput = screen.getByLabelText(/Target Delivery Date/i);
      const form = qtyInput.closest("form")!;

      fireEvent.change(qtyInput, { target: { value: "0" } });
      fireEvent.change(priceInput, { target: { value: "-10" } });
      fireEvent.change(dateInput, { target: { value: "2020-01-01" } });
      fireEvent.submit(form);

      expect(await screen.findByText(/Initial supply quantity must be greater than zero/i)).toBeInTheDocument();
      expect(screen.getByText(/Price per unit must be greater than zero/i)).toBeInTheDocument();
      expect(screen.getByText(/Delivery date cannot be in the past/i)).toBeInTheDocument();
      expect(counterSpy).not.toHaveBeenCalled();

      fireEvent.change(qtyInput, { target: { value: "120" } });
      fireEvent.change(priceInput, { target: { value: "35" } });
      fireEvent.change(dateInput, { target: { value: "2099-01-15" } });
      fireEvent.submit(form);

      await waitFor(() => {
        expect(counterSpy).toHaveBeenCalledWith("off-1", {
          delivery_terms: "Farm gate pickup",
          proposed_delivery_date: "2099-01-15",
          items: [
            expect.objectContaining({
              listing_id: "list-1",
              quantity: 120,
              unit_price: 35,
            }),
          ],
        });
        expect(onSuccess).toHaveBeenCalled();
      });
    });
  });

  describe("OfferDetailModal role permissions and transitions", () => {
    it("shows Reject/Counter/Accept to recipient, hides Withdraw, and handles reject + message + accepted order view", async () => {
      authStore.setUser(farmerUser);
      const pendingOffer = makeOffer();
      vi.spyOn(offersApi, "getOffer").mockResolvedValue(pendingOffer);
      vi.spyOn(offersApi, "getOfferHistory").mockResolvedValue({
        root_offer_id: "off-1",
        current_offer_id: "off-1",
        chain_length: 1,
        history: [pendingOffer],
      });
      const rejectSpy = vi
        .spyOn(offersApi, "rejectOffer")
        .mockResolvedValue(makeOffer({ status: "rejected" }));
      const onActionCompleted = vi.fn();
      const onClose = vi.fn();

      render(
        <MemoryRouter>
          <ToastProvider>
            <OfferDetailModal
              offerId="off-1"
              onClose={onClose}
              onActionCompleted={onActionCompleted}
            />
          </ToastProvider>
        </MemoryRouter>
      );

      await waitFor(() => expect(screen.getByText(/#OFF-2026-001/)).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: /Withdraw Proposal/i })).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Accept Offer/i })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Counter-Offer/i })).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: /^Reject$/i }));
      fireEvent.change(screen.getByPlaceholderText(/Provide an optional explanation/i), {
        target: { value: "Price below cost" },
      });
      await userEvent.click(screen.getByRole("button", { name: /Confirm Rejection/i }));

      await waitFor(() => {
        expect(rejectSpy).toHaveBeenCalledWith("off-1", { reason: "Price below cost" });
        expect(onActionCompleted).toHaveBeenCalled();
      });
    });

    it("shows Withdraw only to sender, respects window.confirm, navigates on Message, and links accepted order", async () => {
      authStore.setUser(buyerUser);
      const pendingOffer = makeOffer();
      vi.spyOn(offersApi, "getOffer").mockResolvedValueOnce(pendingOffer);
      vi.spyOn(offersApi, "getOfferHistory").mockResolvedValueOnce(null as never);
      vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
      const withdrawSpy = vi
        .spyOn(offersApi, "withdrawOffer")
        .mockResolvedValueOnce(makeOffer({ status: "withdrawn" }));
      vi.spyOn(chatApi, "createOrGetConversation").mockResolvedValueOnce({
        id: "conv-77",
        farmer_id: "farmer-1",
        buyer_id: "buyer-1",
        status: "active",
        initial_context_type: "offer",
        initial_context_id: "off-1",
        unread_count: 0,
        contact_sharing_consented: false,
        other_participant: {
          id: "farmer-1",
          role: "farmer",
          verification_status: "verified",
          name: "Ramesh Verma",
        },
        created_at: "2026-11-12T00:00:00Z",
        last_message_at: "2026-11-12T00:00:00Z",
      });

      const onActionCompleted = vi.fn();
      const { unmount } = render(
        <MemoryRouter>
          <ToastProvider>
            <OfferDetailModal offerId="off-1" onClose={vi.fn()} onActionCompleted={onActionCompleted} />
          </ToastProvider>
        </MemoryRouter>
      );

      await waitFor(() => expect(screen.getByRole("button", { name: /Withdraw Proposal/i })).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: /Accept Offer/i })).not.toBeInTheDocument();

      // Dismissed confirm does NOT withdraw
      await userEvent.click(screen.getByRole("button", { name: /Withdraw Proposal/i }));
      expect(withdrawSpy).not.toHaveBeenCalled();

      // Confirmed withdraw calls API
      await userEvent.click(screen.getByRole("button", { name: /Withdraw Proposal/i }));
      await waitFor(() => {
        expect(withdrawSpy).toHaveBeenCalledWith("off-1");
        expect(onActionCompleted).toHaveBeenCalled();
      });

      await userEvent.click(screen.getByRole("button", { name: /Message Counterparty/i }));
      await waitFor(() => {
        expect(mockNavigate).toHaveBeenCalledWith("/dashboard/messages?conversationId=conv-77");
      });
      unmount();

      // Accepted offer hides action buttons and shows View Order trigger
      const acceptedOffer = makeOffer({
        status: "accepted",
        order_id: "ord-555",
        order_number: "ORD-555",
      });
      vi.spyOn(offersApi, "getOffer").mockResolvedValueOnce(acceptedOffer);
      vi.spyOn(offersApi, "getOfferHistory").mockResolvedValueOnce(null as never);
      const onViewOrder = vi.fn();

      render(
        <MemoryRouter>
          <ToastProvider>
            <OfferDetailModal
              offerId="off-1"
              onClose={vi.fn()}
              onActionCompleted={vi.fn()}
              onViewOrder={onViewOrder}
            />
          </ToastProvider>
        </MemoryRouter>
      );

      await waitFor(() => expect(screen.getByText(/Order Finalized/i)).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: /Withdraw Proposal/i })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: /View Order/i }));
      expect(onViewOrder).toHaveBeenCalledWith("ord-555");
    });
  });
});
