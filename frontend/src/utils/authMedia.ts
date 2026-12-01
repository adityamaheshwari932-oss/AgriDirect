import { apiClient } from "../api/client";

export function toApiPath(rawUrl: string): string {
  if (rawUrl.startsWith("http://") || rawUrl.startsWith("https://")) {
    return rawUrl;
  }
  return rawUrl.startsWith("/api/v1") ? rawUrl.slice("/api/v1".length) : rawUrl;
}

/**
 * Fetch a protected media or document URL with Bearer authentication and open it cleanly.
 */
export async function openAuthenticatedBlob(
  url: string,
  fallbackFilename?: string
): Promise<void> {
  const { blob, filename } = await apiClient.downloadBlob(toApiPath(url));
  const objectUrl = URL.createObjectURL(blob);
  const opened = window.open(objectUrl, "_blank", "noopener,noreferrer");
  if (!opened) {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename || fallbackFilename || "document";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }
  setTimeout(() => {
    URL.revokeObjectURL(objectUrl);
  }, 60_000);
}
