import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PaymentRecordModal } from "./PaymentRecordModal";
import { PaymentComplaintModal } from "./PaymentComplaintModal";
import { paymentsApi } from "../../api/payments";
import type { PaymentComplaint, PaymentRecord } from "../../types/payments";

describe("Payment Workflow Modals (Record-Keeping Only)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  describe("PaymentRecordModal", () => {
    it("displays off-platform disclaimer (no gateway/escrow language) and rejects invalid amounts/dates/oversized proofs", async () => {
      const recordSpy = vi.spyOn(paymentsApi, "recordPayment");

      render(
        <PaymentRecordModal
          isOpen={true}
          orderId="ord-1"
          orderNumber="ORD-2026-001"
          maxPayableAmount="15000.00"
          onClose={vi.fn()}
          onSuccess={vi.fn()}
        />
      );

      expect(screen.getByText(/AgriDirect does not process or hold payments/i)).toBeInTheDocument();
      expect(screen.getByText(/15,000\.00/)).toBeInTheDocument();

      const form = screen.getByRole("button", { name: /Record Direct Bank Payment/i }).closest("form")!;

      fireEvent.change(screen.getByLabelText(/Settled Amount/i), { target: { value: "0" } });
      fireEvent.submit(form);
      expect(await screen.findByText(/Please enter a valid positive payment amount/i)).toBeInTheDocument();

      fireEvent.change(screen.getByLabelText(/Settled Amount/i), { target: { value: "5000" } });
      fireEvent.change(screen.getByLabelText(/Transfer Execution Date/i), { target: { value: "" } });
      fireEvent.submit(form);
      expect(await screen.findByText(/Please select the date the off-platform transfer took place/i)).toBeInTheDocument();

      const oversizedFile = new File(["x"], "huge.pdf", { type: "application/pdf" });
      Object.defineProperty(oversizedFile, "size", { value: 11 * 1024 * 1024 });
      const fileInput = screen.getByLabelText(/Bank Transfer Receipt/i);
      fireEvent.change(fileInput, { target: { files: [oversizedFile] } });
      expect(await screen.findByText(/must not exceed 10 MB/i)).toBeInTheDocument();

      expect(recordSpy).not.toHaveBeenCalled();
    });

    it("submits valid payload with 2-decimal formatted amount, shows loading state, and preserves modal on API failure", async () => {
      const createdPayment: PaymentRecord = {
        id: "pay-1",
        order_id: "ord-1",
        recorded_by_user_id: "buyer-1",
        amount: "2500.50",
        payment_method: "bank_transfer",
        payment_date: "2026-11-28",
        reference_number: "UTR987654",
        status: "recorded",
        has_proof: true,
        has_historical_acknowledgement: false,
        created_at: "2026-11-28T10:00:00Z",
        updated_at: "2026-11-28T10:00:00Z",
      };
      let resolveSave: ((p: PaymentRecord) => void) | null = null;
      const recordSpy = vi
        .spyOn(paymentsApi, "recordPayment")
        .mockImplementationOnce(() => new Promise((r) => { resolveSave = r; }));

      const onSuccess = vi.fn();
      const onClose = vi.fn();
      const { rerender } = render(
        <PaymentRecordModal
          isOpen={true}
          orderId="ord-1"
          orderNumber="ORD-2026-001"
          onClose={onClose}
          onSuccess={onSuccess}
        />
      );

      const proof = new File(["pdf-bytes"], "receipt.pdf", { type: "application/pdf" });
      const user = userEvent.setup();
      await user.type(screen.getByLabelText(/Settled Amount/i), "2500.5");
      await user.selectOptions(screen.getByLabelText(/Direct Transfer Channel/i), "bank_transfer");
      fireEvent.change(screen.getByLabelText(/Transfer Execution Date/i), { target: { value: "2026-11-28" } });
      await user.type(screen.getByLabelText(/Bank Transaction UTR/i), "  UTR987654  ");
      fireEvent.change(screen.getByLabelText(/Bank Transfer Receipt/i), { target: { files: [proof] } });

      expect(screen.getByText("receipt.pdf")).toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: /Record Direct Bank Payment/i }));

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Recording/i })).toBeDisabled();
      });
      expect(recordSpy).toHaveBeenCalledWith("ord-1", {
        amount: "2500.50",
        payment_method: "bank_transfer",
        payment_date: "2026-11-28",
        reference_number: "UTR987654",
        proof_file: proof,
      });

      resolveSave!(createdPayment);
      await waitFor(() => {
        expect(onSuccess).toHaveBeenCalledWith(createdPayment);
        expect(onClose).toHaveBeenCalled();
      });

      // Error branch keeps modal open and surfaces error message
      recordSpy.mockRejectedValueOnce(new Error("Amount exceeds remaining payable headroom"));
      const failSuccess = vi.fn();
      const failClose = vi.fn();
      rerender(
        <PaymentRecordModal
          isOpen={true}
          orderId="ord-1"
          orderNumber="ORD-2026-001"
          onClose={failClose}
          onSuccess={failSuccess}
        />
      );

      await user.click(screen.getByRole("button", { name: /Record Direct Bank Payment/i }));
      expect(await screen.findByText(/Amount exceeds remaining payable headroom/i)).toBeInTheDocument();
      expect(failSuccess).not.toHaveBeenCalled();
      expect(failClose).not.toHaveBeenCalled();
    });
  });

  describe("PaymentComplaintModal", () => {
    it("enforces narrative min length and 10MB evidence cap, submits valid complaint, and displays API failures", async () => {
      const complaintSpy = vi.spyOn(paymentsApi, "filePaymentComplaint");
      const onSuccess = vi.fn();
      const onClose = vi.fn();

      const { rerender } = render(
        <PaymentComplaintModal
          isOpen={true}
          paymentId="pay-1"
          paymentAmount="7500"
          orderNumber="ORD-2026-001"
          onClose={onClose}
          onSuccess={onSuccess}
        />
      );

      const form = screen.getByRole("button", { name: /Submit Formal Dispute/i }).closest("form")!;
      fireEvent.change(screen.getByLabelText(/Factual Ground for Dispute/i), { target: { value: "bad" } });
      fireEvent.submit(form);
      expect(
        await screen.findByText(/Please provide a detailed dispute narrative \(at least 5 characters\)/i)
      ).toBeInTheDocument();

      const hugeFile = new File(["big"], "stmt.pdf", { type: "application/pdf" });
      Object.defineProperty(hugeFile, "size", { value: 12 * 1024 * 1024 });
      fireEvent.change(screen.getByLabelText(/Attach Bank Statement/i), {
        target: { files: [hugeFile] },
      });
      expect(await screen.findByText(/Evidence document must not exceed 10 MB/i)).toBeInTheDocument();
      expect(complaintSpy).not.toHaveBeenCalled();

      const validEvidence = new File(["bank-stmt"], "statement.png", { type: "image/png" });
      const createdComplaint: PaymentComplaint = {
        id: "comp-1",
        payment_record_id: "pay-1",
        complainant_user_id: "farmer-1",
        complaint_reason: "Funds never credited to farmer bank account",
        has_evidence: true,
        status: "open",
        created_at: "2026-11-28T10:00:00Z",
        updated_at: "2026-11-28T10:00:00Z",
      };
      complaintSpy.mockResolvedValueOnce(createdComplaint);

      fireEvent.change(screen.getByLabelText(/Attach Bank Statement/i), {
        target: { files: [validEvidence] },
      });
      fireEvent.change(screen.getByLabelText(/Factual Ground for Dispute/i), {
        target: { value: "  Funds never credited to farmer bank account  " },
      });
      fireEvent.submit(form);

      await waitFor(() => {
        expect(complaintSpy).toHaveBeenCalledWith("pay-1", {
          complaint_reason: "Funds never credited to farmer bank account",
          evidence_file: validEvidence,
        });
        expect(onSuccess).toHaveBeenCalledWith(createdComplaint);
        expect(onClose).toHaveBeenCalled();
      });

      // Failure path
      complaintSpy.mockRejectedValueOnce(new Error("Maximum complaint limit reached for this payment"));
      const failSuccess = vi.fn();
      rerender(
        <PaymentComplaintModal
          isOpen={true}
          paymentId="pay-1"
          paymentAmount="7500"
          orderNumber="ORD-2026-001"
          onClose={vi.fn()}
          onSuccess={failSuccess}
        />
      );
      fireEvent.submit(screen.getByRole("button", { name: /Submit Formal Dispute/i }).closest("form")!);
      expect(await screen.findByText(/Maximum complaint limit reached for this payment/i)).toBeInTheDocument();
      expect(failSuccess).not.toHaveBeenCalled();
    });
  });
});
