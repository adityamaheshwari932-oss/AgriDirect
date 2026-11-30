import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DealTransportSection } from "./DealTransportSection";
import { TransportConnectionModal } from "./TransportConnectionModal";
import { TransporterCard } from "./TransporterCard";
import { TransporterDetailModal } from "./TransporterDetailModal";
import { TransporterDashboardPage } from "../../pages/TransporterDashboardPage";
import { transportersApi } from "../../api/transporters";
import { verificationApi } from "../../api/verification";
import { authStore } from "../../store/authStore";
import type {
  ServiceArea,
  TransportConnectionRequest,
  TransporterDetail,
  TransporterSearchResult,
} from "../../types/transporter";
import type { User } from "../../types";

const makeUser = (role: "farmer" | "buyer" | "transporter", id: string, verified = true): User => ({
  id,
  email: `${role}@example.com`,
  role,
  verification_status: verified ? "verified" : "unverified",
  account_status: "active",
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
});

const makeArea = (id: string, state = "Maharashtra", district = "Nashik"): ServiceArea => ({
  id,
  transporter_profile_id: "tp-1",
  state,
  district,
  coverage_type: "both",
  is_active: true,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
});

const makeTransporterResult = (
  overrides: Partial<TransporterSearchResult> = {}
): TransporterSearchResult => ({
  id: "tp-1",
  user_id: "tp-user-1",
  business_name: "Sahyadri Agri Haulage",
  contact_name: "Santosh Shinde",
  phone_number: "+919876543210",
  transport_type: "refrigerated",
  vehicle_capacity_kg: 5000,
  vehicle_registration_number: "MH-14-GH-1212",
  experience_years: 6,
  operating_states: "Maharashtra, Gujarat",
  bio: "Cold chain agricultural freight.",
  is_available: true,
  verification_status: "verified",
  service_areas: [makeArea("sa-1")],
  ...overrides,
});

const makeConnectionReq = (
  overrides: Partial<TransportConnectionRequest> = {}
): TransportConnectionRequest => ({
  id: "creq-1",
  requester_id: "farmer-1",
  requester_name: "Ramesh Verma",
  requester_role: "farmer",
  transporter_id: "tp-user-1",
  transporter_business_name: "Sahyadri Agri Haulage",
  transporter_contact_name: "Santosh Shinde",
  transporter_phone: "+919876543210",
  order_id: "ord-1",
  status: "pending",
  pickup_state: "Madhya Pradesh",
  pickup_district: "Sehore",
  delivery_state: "Maharashtra",
  delivery_district: "Pune",
  cargo_description: "Sharbati Wheat",
  weight_kg: 2000,
  required_delivery_date: "2026-12-20",
  created_at: "2026-11-12T10:00:00Z",
  updated_at: "2026-11-12T10:00:00Z",
  ...overrides,
});

describe("Transportation Workflow & Bilateral Lifecycle", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    authStore.reset();
  });

  afterEach(() => {
    authStore.reset();
  });

  describe("DealTransportSection bilateral assignment lifecycle", () => {
    it("displays requester Cancel button for pending request, hides approval controls from requester, and calls cancelConnectionRequest", async () => {
      authStore.setUser(makeUser("farmer", "farmer-1", true));
      const pendingReq = makeConnectionReq({
        status: "pending",
        requester_id: "farmer-1",
        can_current_user_approve: false,
      });

      const listSpy = vi
        .spyOn(transportersApi, "listConnectionRequests")
        .mockResolvedValue({ total: 1, items: [pendingReq] });
      vi.spyOn(transportersApi, "discoverTransporters").mockResolvedValue({ total: 0, items: [] });
      const cancelSpy = vi
        .spyOn(transportersApi, "cancelConnectionRequest")
        .mockResolvedValueOnce(makeConnectionReq({ status: "cancelled" }));
      const onTransportUpdated = vi.fn();

      render(
        <MemoryRouter>
          <DealTransportSection
            orderId="ord-1"
            orderNumber="ORD-1"
            canRequest={true}
            onTransportUpdated={onTransportUpdated}
          />
        </MemoryRouter>
      );

      await waitFor(() => {
        expect(screen.getByText(/Pending Response/i)).toBeInTheDocument();
      });

      expect(screen.queryByRole("button", { name: /Approve Assignment/i })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: /Cancel Request/i }));

      await waitFor(() => {
        expect(cancelSpy).toHaveBeenCalledWith("creq-1");
        expect(listSpy).toHaveBeenCalledTimes(2);
        expect(onTransportUpdated).toHaveBeenCalled();
      });
    });

    it("prompts counterparty approval ONLY after transporter_accepted when can_current_user_approve=true, and approves bilaterally", async () => {
      authStore.setUser(makeUser("buyer", "buyer-1", true));
      const acceptedReq = makeConnectionReq({
        status: "transporter_accepted",
        requester_id: "farmer-1",
        can_current_user_approve: true,
        response_notes: "Can reach farm gate at 07:00",
      });
      const approvedReq = makeConnectionReq({
        status: "counterparty_approved",
        counterparty_name: "Deccan Foods",
        can_current_user_approve: false,
      });

      vi.spyOn(transportersApi, "listConnectionRequests")
        .mockResolvedValueOnce({ total: 1, items: [acceptedReq] })
        .mockResolvedValueOnce({ total: 1, items: [approvedReq] });
      vi.spyOn(transportersApi, "discoverTransporters").mockResolvedValue({ total: 0, items: [] });
      const approveSpy = vi
        .spyOn(transportersApi, "approveConnectionRequest")
        .mockResolvedValueOnce(approvedReq);
      const onTransportUpdated = vi.fn();

      render(
        <MemoryRouter>
          <DealTransportSection
            orderId="ord-1"
            orderNumber="ORD-1"
            onTransportUpdated={onTransportUpdated}
          />
        </MemoryRouter>
      );

      await waitFor(() => {
        expect(screen.getByText(/Accepted — Awaiting Counterparty Approval/i)).toBeInTheDocument();
        expect(
          screen.getByText(/Approval Required: Transporter Accepted Assignment/i)
        ).toBeInTheDocument();
      });

      await userEvent.click(screen.getByRole("button", { name: /Approve Assignment/i }));

      await waitFor(() => {
        expect(approveSpy).toHaveBeenCalledWith("creq-1");
        expect(screen.getByText(/Assignment Confirmed/i)).toBeInTheDocument();
        expect(screen.getByText(/Assignment approved by Deccan Foods/i)).toBeInTheDocument();
        expect(onTransportUpdated).toHaveBeenCalled();
      });
    });

    it("supports counterparty assignment rejection with reason -> shows Assignment Rejected and unassigned status", async () => {
      authStore.setUser(makeUser("buyer", "buyer-1", true));
      const acceptedReq = makeConnectionReq({
        status: "accepted",
        requester_id: "farmer-1",
        can_current_user_approve: true,
      });
      const rejectedReq = makeConnectionReq({
        status: "counterparty_rejected",
        counterparty_rejection_reason: "Prefer refrigerated vehicle",
        can_current_user_approve: false,
      });

      vi.spyOn(transportersApi, "listConnectionRequests")
        .mockResolvedValueOnce({ total: 1, items: [acceptedReq] })
        .mockResolvedValueOnce({ total: 1, items: [rejectedReq] });
      vi.spyOn(transportersApi, "discoverTransporters").mockResolvedValue({ total: 0, items: [] });
      const rejectSpy = vi
        .spyOn(transportersApi, "rejectConnectionRequest")
        .mockResolvedValueOnce(rejectedReq);

      render(
        <MemoryRouter>
          <DealTransportSection orderId="ord-1" orderNumber="ORD-1" />
        </MemoryRouter>
      );

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Reject Assignment/i })).toBeInTheDocument();
      });

      await userEvent.click(screen.getByRole("button", { name: /Reject Assignment/i }));
      await userEvent.type(
        screen.getByPlaceholderText(/Alternative arrangement preferred/i),
        "Prefer refrigerated vehicle"
      );
      await userEvent.click(screen.getByRole("button", { name: /Confirm Rejection/i }));

      await waitFor(() => {
        expect(rejectSpy).toHaveBeenCalledWith("creq-1", {
          counterparty_rejection_reason: "Prefer refrigerated vehicle",
        });
        expect(screen.getByText(/Assignment Rejected/i)).toBeInTheDocument();
        expect(screen.getByText(/Prefer refrigerated vehicle/i)).toBeInTheDocument();
      });
    });

    it("surfaces API errors on approval failure, renders verification banner when unverified, and renders empty state", async () => {
      authStore.setUser(makeUser("buyer", "buyer-1", false));
      const acceptedReq = makeConnectionReq({
        status: "transporter_accepted",
        requester_id: "farmer-1",
        can_current_user_approve: true,
      });

      vi.spyOn(transportersApi, "listConnectionRequests")
        .mockResolvedValueOnce({ total: 1, items: [acceptedReq] })
        .mockResolvedValueOnce({ total: 0, items: [] });
      vi.spyOn(transportersApi, "discoverTransporters").mockResolvedValue({ total: 0, items: [] });
      vi.spyOn(transportersApi, "approveConnectionRequest").mockRejectedValueOnce(
        new Error("Verification required before approving assignment")
      );

      const { unmount } = render(
        <MemoryRouter>
          <DealTransportSection orderId="ord-1" offerId="off-1" offerNumber="OFF-1" />
        </MemoryRouter>
      );

      await waitFor(() => {
        expect(screen.getByText(/Account verification is required to request transportation services/i)).toBeInTheDocument();
      });

      await userEvent.click(screen.getByRole("button", { name: /Approve Assignment/i }));
      expect(
        await screen.findByText(/Verification required before approving assignment/i)
      ).toBeInTheDocument();
      unmount();

      render(
        <MemoryRouter>
          <DealTransportSection orderId="ord-2" />
        </MemoryRouter>
      );
      await waitFor(() => {
        expect(screen.getByText(/No carriers contacted yet for this transaction/i)).toBeInTheDocument();
        expect(screen.getByRole("link", { name: /Find Route Transporters/i })).toHaveAttribute(
          "href",
          expect.stringContaining("/dashboard/transporters?")
        );
      });
    });
  });

  describe("TransportConnectionModal", () => {
    it("blocks unverified users, handles 409 conflict warning, and resets stale error when switching transporters", async () => {
      authStore.setUser(makeUser("farmer", "farmer-1", false));
      const { rerender } = render(
        <MemoryRouter>
          <TransportConnectionModal
            transporter={makeTransporterResult()}
            orderId="ord-1"
            isOpen={true}
            onClose={vi.fn()}
            onSuccess={vi.fn()}
          />
        </MemoryRouter>
      );

      expect(screen.getByRole("button", { name: /Send Transport Request/i })).toBeDisabled();
      expect(screen.getByText(/Account Verification Required/i)).toBeInTheDocument();

      // Verified farmer receives 409 conflict on Transporter A, then opens for Transporter B
      authStore.setUser(makeUser("farmer", "farmer-1", true));
      vi.spyOn(transportersApi, "createConnectionRequest").mockRejectedValueOnce(
        new Error("409 request already exists")
      );

      const transporterA = makeTransporterResult({ id: "tp-a", user_id: "tp-u-a", business_name: "Alpha Freight" });
      const transporterB = makeTransporterResult({ id: "tp-b", user_id: "tp-u-b", business_name: "Beta Logistics" });

      rerender(
        <MemoryRouter>
          <TransportConnectionModal
            transporter={transporterA}
            orderId="ord-1"
            isOpen={true}
            onClose={vi.fn()}
            onSuccess={vi.fn()}
          />
        </MemoryRouter>
      );

      await userEvent.click(screen.getByRole("button", { name: /Send Transport Request/i }));
      expect(
        await screen.findByText(/A pending or active transportation request already exists/i)
      ).toBeInTheDocument();

      // Close and reopen for Transporter B -> stale error banner must be cleared
      rerender(
        <MemoryRouter>
          <TransportConnectionModal
            transporter={null}
            orderId="ord-1"
            isOpen={false}
            onClose={vi.fn()}
            onSuccess={vi.fn()}
          />
        </MemoryRouter>
      );
      rerender(
        <MemoryRouter>
          <TransportConnectionModal
            transporter={transporterB}
            orderId="ord-1"
            isOpen={true}
            onClose={vi.fn()}
            onSuccess={vi.fn()}
          />
        </MemoryRouter>
      );

      expect(screen.getByText(/Beta Logistics/i)).toBeInTheDocument();
      expect(
        screen.queryByText(/A pending or active transportation request already exists/i)
      ).not.toBeInTheDocument();
    });

    it("requires cargo description or deal context and shows error if transporter user_id is missing", async () => {
      authStore.setUser(makeUser("farmer", "farmer-1", true));
      const createSpy = vi.spyOn(transportersApi, "createConnectionRequest");

      const { rerender } = render(
        <MemoryRouter>
          <TransportConnectionModal
            transporter={makeTransporterResult({ user_id: "" })}
            orderId="ord-1"
            isOpen={true}
            onClose={vi.fn()}
            onSuccess={vi.fn()}
          />
        </MemoryRouter>
      );

      fireEvent.submit(screen.getByRole("button", { name: /Send Transport Request/i }).closest("form")!);
      expect(await screen.findByText(/Transporter user identifier is missing/i)).toBeInTheDocument();

      rerender(
        <MemoryRouter>
          <TransportConnectionModal
            transporter={makeTransporterResult()}
            isOpen={true}
            onClose={vi.fn()}
            onSuccess={vi.fn()}
          />
        </MemoryRouter>
      );

      fireEvent.submit(screen.getByRole("button", { name: /Send Transport Request/i }).closest("form")!);
      expect(
        await screen.findByText(/Please describe the cargo or select an active transaction/i)
      ).toBeInTheDocument();
      expect(createSpy).not.toHaveBeenCalled();
    });
  });

  describe("TransporterCard & TransporterDetailModal", () => {
    it("renders In Transit availability, truncates >4 service areas, and transitions DetailModal -> RequestConnect", async () => {
      const fiveAreas = [1, 2, 3, 4, 5].map((n) => makeArea(`sa-${n}`, "Maharashtra", `Dist-${n}`));
      const busyTransporter = makeTransporterResult({
        is_available: false,
        service_areas: fiveAreas,
      });

      const onViewDetails = vi.fn();
      const onRequestConnect = vi.fn();

      render(
        <TransporterCard
          transporter={busyTransporter}
          onViewDetails={onViewDetails}
          onRequestConnect={onRequestConnect}
        />
      );

      expect(screen.getByText("In Transit")).toBeInTheDocument();
      expect(screen.getByText("Declared Coverage (5)")).toBeInTheDocument();
      expect(screen.getByText("+1 more")).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: /View Details/i }));
      expect(onViewDetails).toHaveBeenCalledWith(busyTransporter);

      const onCloseDetail = vi.fn();
      const onConnectFromDetail = vi.fn();
      render(
        <TransporterDetailModal
          transporter={makeTransporterResult({ service_areas: [] })}
          isOpen={true}
          onClose={onCloseDetail}
          onRequestConnect={onConnectFromDetail}
        />
      );

      expect(screen.getByText(/No specific regional service areas declared yet/i)).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: /Request Transport Services/i }));
      expect(onCloseDetail).toHaveBeenCalled();
      expect(onConnectFromDetail).toHaveBeenCalled();
    });
  });

  describe("TransporterDashboardPage incoming request & service-area workflows", () => {
    const baseDetail: TransporterDetail = {
      id: "tp-prof-1",
      user_id: "tp-user-1",
      business_name: "Sahyadri Agri Haulage",
      contact_name: "Santosh Shinde",
      phone_number: "+919876543210",
      transport_type: "refrigerated",
      vehicle_capacity_kg: 5000,
      vehicle_registration_number: "MH-14-GH-1212",
      is_available: true,
      experience_years: 6,
      operating_states: "Maharashtra",
      bio: "Cold chain freight.",
      verification_status: "verified",
      created_at: "2026-11-01T00:00:00Z",
      updated_at: "2026-11-01T00:00:00Z",
      service_areas: [makeArea("sa-1", "Maharashtra", "Nashik")],
    };

    beforeEach(() => {
      authStore.setUser(makeUser("transporter", "tp-user-1", true));
      vi.spyOn(verificationApi, "getMyVerification").mockResolvedValue(null);
      vi.spyOn(transportersApi, "getMyProfile").mockResolvedValue(baseDetail);
    });

    it("filters incoming requests and lets transporter accept (moving to awaiting counterparty) or decline with required reason", async () => {
      const reqAccept = makeConnectionReq({
        id: "req-a",
        requester_name: "Farmer Ramesh",
        status: "pending",
      });
      const reqDecline = makeConnectionReq({
        id: "req-b",
        requester_name: "Buyer Deccan",
        status: "pending",
      });

      vi.spyOn(transportersApi, "listConnectionRequests").mockResolvedValueOnce({
        total: 2,
        items: [reqAccept, reqDecline],
      });
      const acceptSpy = vi
        .spyOn(transportersApi, "acceptConnectionRequest")
        .mockResolvedValueOnce({
          ...reqAccept,
          status: "transporter_accepted",
          response_notes: "Truck arriving at 08:00",
        });
      const declineSpy = vi
        .spyOn(transportersApi, "declineConnectionRequest")
        .mockResolvedValueOnce({
          ...reqDecline,
          status: "declined",
          rejection_reason: "Vehicle in maintenance",
        });

      render(
        <MemoryRouter>
          <TransporterDashboardPage />
        </MemoryRouter>
      );

      await waitFor(() => {
        expect(screen.getByText("Farmer Ramesh")).toBeInTheDocument();
        expect(screen.getByText("Buyer Deccan")).toBeInTheDocument();
      });

      // Accept first request with optional loading note -> NOT confirmed yet, awaits counterparty approval
      const acceptButtons = screen.getAllByRole("button", { name: /Accept Request/i });
      await userEvent.click(acceptButtons[0]);
      await userEvent.type(
        screen.getByPlaceholderText(/Can dispatch vehicle tomorrow/i),
        "Truck arriving at 08:00"
      );
      await userEvent.click(screen.getByRole("button", { name: /Confirm Acceptance/i }));

      await waitFor(() => {
        expect(acceptSpy).toHaveBeenCalledWith("req-a", { response_notes: "Truck arriving at 08:00" });
        expect(screen.getByText(/Accepted — Awaiting Counterparty Approval/i)).toBeInTheDocument();
      });

      // Decline second request requires non-empty reason
      await userEvent.click(screen.getByRole("button", { name: /Decline Request/i }));
      const confirmDecline = screen.getByRole("button", { name: /Confirm Decline/i });
      expect(confirmDecline).toBeDisabled();

      await userEvent.type(
        screen.getByPlaceholderText(/Vehicle already fully booked/i),
        "Vehicle in maintenance"
      );
      expect(confirmDecline).toBeEnabled();
      await userEvent.click(confirmDecline);

      await waitFor(() => {
        expect(declineSpy).toHaveBeenCalledWith("req-b", {
          rejection_reason: "Vehicle in maintenance",
          response_notes: undefined,
        });
      });

      // Filter pills slice displayed requests
      await userEvent.click(screen.getByRole("button", { name: /^Declined/i }));
      expect(screen.getByText("Buyer Deccan")).toBeInTheDocument();
      expect(screen.queryByText("Farmer Ramesh")).not.toBeInTheDocument();
    });

    it("adds a new service area with validation and deletes an existing service area with confirmation", async () => {
      vi.spyOn(transportersApi, "listConnectionRequests").mockResolvedValueOnce({
        total: 0,
        items: [],
      });
      const addAreaSpy = vi
        .spyOn(transportersApi, "addServiceArea")
        .mockResolvedValueOnce(makeArea("sa-2", "Gujarat", "Surat"));
      const deleteAreaSpy = vi
        .spyOn(transportersApi, "deleteServiceArea")
        .mockResolvedValueOnce({ status: "ok", message: "Removed" });
      vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);

      render(
        <MemoryRouter>
          <TransporterDashboardPage />
        </MemoryRouter>
      );

      await waitFor(() => {
        expect(screen.getByText(/Maharashtra • Nashik/i)).toBeInTheDocument();
      });

      await userEvent.click(screen.getByRole("button", { name: /Add Coverage Area/i }));
      const modalForm = screen.getByRole("button", { name: /Save Coverage Area/i }).closest("form")!;

      fireEvent.submit(modalForm);
      expect(await screen.findByText(/State and District are required/i)).toBeInTheDocument();
      expect(addAreaSpy).not.toHaveBeenCalled();

      fireEvent.change(within(modalForm).getByPlaceholderText(/e\.g\. Maharashtra/i), {
        target: { value: "Gujarat" },
      });
      fireEvent.change(within(modalForm).getByPlaceholderText(/e\.g\. Pune/i), {
        target: { value: "Surat" },
      });
      fireEvent.submit(modalForm);

      await waitFor(() => {
        expect(addAreaSpy).toHaveBeenCalledWith(
          expect.objectContaining({ state: "Gujarat", district: "Surat", coverage_type: "both" })
        );
        expect(screen.getByText(/Gujarat • Surat/i)).toBeInTheDocument();
      });

      const deleteButtons = screen.getAllByTitle(/Remove service area/i);
      await userEvent.click(deleteButtons[0]);
      expect(deleteAreaSpy).not.toHaveBeenCalled();

      await userEvent.click(deleteButtons[0]);
      await waitFor(() => {
        expect(deleteAreaSpy).toHaveBeenCalledWith("sa-1");
        expect(screen.queryByText(/Maharashtra • Nashik/i)).not.toBeInTheDocument();
      });
    });
  });
});
