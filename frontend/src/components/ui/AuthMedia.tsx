import React, { useEffect, useState } from "react";
import { Image as ImageIcon } from "lucide-react";
import { apiClient } from "../../api/client";
import { toApiPath } from "../../utils/authMedia";

interface AuthImageProps {
  src: string;
  alt: string;
  className?: string;
}

/**
 * Renders a protected backend image endpoint using an authenticated blob fetch
 * with automatic object URL cleanup on unmount or source change.
 */
export const AuthImage: React.FC<AuthImageProps> = ({ src, alt, className }) => {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    const controller = new AbortController();

    setFailed(false);
    setObjectUrl(null);

    const load = async () => {
      try {
        const { blob } = await apiClient.downloadBlob(toApiPath(src), {
          signal: controller.signal,
        });
        if (!active) return;
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
      } catch {
        if (active) {
          setFailed(true);
        }
      }
    };

    void load();

    return () => {
      active = false;
      controller.abort();
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [src]);

  if (failed || !objectUrl) {
    return (
      <div
        className={`flex items-center justify-center bg-secondary/40 text-muted-foreground ${className || ""}`}
        role="img"
        aria-label={alt}
      >
        <ImageIcon className="w-5 h-5 opacity-50" aria-hidden="true" />
      </div>
    );
  }

  return <img src={objectUrl} alt={alt} className={className} />;
};
