import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContactShareModal } from "./ContactShareModal";
import { AttachmentModal } from "./AttachmentModal";
import { chatApi } from "../../api/chat";

describe("Chat Modals: ContactShareModal & AttachmentModal", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  describe("ContactShareModal", () => {
    it("requests bilateral contact disclosure when consent is not yet granted and surfaces API errors", async () => {
      const reqSpy = vi
        .spyOn(chatApi, "requestContactSharing")
        .mockResolvedValueOnce({} as never)
        .mockRejectedValueOnce(new Error("Contact share request already pending"));

      const onRequestSent = vi.fn();
      const { rerender } = render(
        <ContactShareModal
          isOpen={true}
          conversationId="conv-1"
          hasConsent={false}
          onClose={vi.fn()}
          onRequestSent={onRequestSent}
        />
      );

      expect(screen.getByText(/Request Contact Sharing/i)).toBeInTheDocument();
      expect(
        screen.getByText(/disclosed only after both counterparties explicitly grant mutual consent/i)
      ).toBeInTheDocument();

      const user = userEvent.setup();
      await user.type(screen.getByLabelText(/Message to Counterparty/i), "  Call before loading  ");
      await user.click(screen.getByRole("button", { name: /Request Contact Disclosure/i }));

      await waitFor(() => {
        expect(reqSpy).toHaveBeenCalledWith("conv-1", { notes: "Call before loading" });
        expect(onRequestSent).toHaveBeenCalledTimes(1);
        expect(
          screen.getByText(/Contact sharing request sent\. Awaiting counterparty approval/i)
        ).toBeInTheDocument();
      });

      // Second error call displays error
      rerender(
        <ContactShareModal
          isOpen={true}
          conversationId="conv-2"
          hasConsent={false}
          onClose={vi.fn()}
          onRequestSent={onRequestSent}
        />
      );
      await user.click(screen.getByRole("button", { name: /Request Contact Disclosure/i }));
      expect(await screen.findByText(/Contact share request already pending/i)).toBeInTheDocument();
    });

    it("loads and renders disclosed phone/email links when mutual consent is granted and handles load failure", async () => {
      vi.spyOn(chatApi, "getContactDetails")
        .mockResolvedValueOnce({
          id: "farmer-1",
          name: "Ramesh Verma",
          role: "farmer",
          phone_number: "+919800000001",
          email: "ramesh@farm.test",
        })
        .mockRejectedValueOnce(new Error("403 Mutual consent required"));

      const { unmount } = render(
        <ContactShareModal
          isOpen={true}
          conversationId="conv-1"
          hasConsent={true}
          onClose={vi.fn()}
          onRequestSent={vi.fn()}
        />
      );

      await waitFor(() => {
        expect(screen.getByText(/Ramesh Verma \(farmer\)/i)).toBeInTheDocument();
        expect(screen.getByRole("link", { name: "+919800000001" })).toHaveAttribute(
          "href",
          "tel:+919800000001"
        );
        expect(screen.getByRole("link", { name: "ramesh@farm.test" })).toHaveAttribute(
          "href",
          "mailto:ramesh@farm.test"
        );
      });
      unmount();

      render(
        <ContactShareModal
          isOpen={true}
          conversationId="conv-2"
          hasConsent={true}
          onClose={vi.fn()}
          onRequestSent={vi.fn()}
        />
      );
      expect(await screen.findByText(/403 Mutual consent required/i)).toBeInTheDocument();
    });
  });

  describe("AttachmentModal", () => {
    it("rejects oversized (>10MB) and unsupported (.exe) files, clears stale valid file on error, and attaches valid files cleanly", async () => {
      const onAttach = vi.fn();
      const onClose = vi.fn();

      const { container } = render(
        <AttachmentModal isOpen={true} onClose={onClose} onAttach={onAttach} />
      );

      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      const sendBtn = screen.getByRole("button", { name: /Send Attachment/i });
      expect(sendBtn).toBeDisabled();

      // Valid PDF file
      const validPdf = new File(["pdf-content"], "weighbridge.pdf", { type: "application/pdf" });
      fireEvent.change(fileInput, { target: { files: [validPdf] } });
      expect(screen.getByText("weighbridge.pdf")).toBeInTheDocument();
      expect(sendBtn).toBeEnabled();

      // Selecting unsupported .exe must show error AND clear previously selected valid file
      const badExe = new File(["mz"], "malware.exe", { type: "application/x-msdownload" });
      fireEvent.change(fileInput, { target: { files: [badExe] } });
      expect(await screen.findByText(/Unsupported file type/i)).toBeInTheDocument();
      expect(screen.queryByText("weighbridge.pdf")).not.toBeInTheDocument();
      expect(sendBtn).toBeDisabled();

      // Oversized file > 10 MB
      const bigPng = new File(["img"], "huge.png", { type: "image/png" });
      Object.defineProperty(bigPng, "size", { value: 11 * 1024 * 1024 });
      fireEvent.change(fileInput, { target: { files: [bigPng] } });
      expect(await screen.findByText(/File size exceeds 10 MB limit/i)).toBeInTheDocument();
      expect(sendBtn).toBeDisabled();

      // Valid PNG + caption submits cleanly
      const validPng = new File(["png-data"], "lot.png", { type: "image/png" });
      fireEvent.change(fileInput, { target: { files: [validPng] } });
      expect(screen.getByText("lot.png")).toBeInTheDocument();

      await userEvent.type(screen.getByLabelText(/Accompanying Message Caption/i), "  Lot photo  ");
      await userEvent.click(sendBtn);

      expect(onAttach).toHaveBeenCalledWith(validPng, "Lot photo");
      expect(onClose).toHaveBeenCalledTimes(1);
    });
  });
});
