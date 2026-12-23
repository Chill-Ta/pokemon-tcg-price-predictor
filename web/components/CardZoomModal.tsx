"use client";

import React, { useEffect, useState } from "react";
import { X, ZoomIn } from "lucide-react";

interface Props {
  src: string;
  alt: string;
  subtitle?: string;
  onClose: () => void;
}

export default function CardZoomModal({ src, alt, subtitle, onClose }: Props) {
  // Upgrade TCGplayer CDN 400x400 to 1000x1000 when zoomed, with fallback to original src
  const hiResSrc = src.includes("_in_400x400.jpg")
    ? src.replace("_in_400x400.jpg", "_in_1000x1000.jpg")
    : src;
  const [imgSrc, setImgSrc] = useState(hiResSrc);

  useEffect(() => {
    setImgSrc(hiResSrc);
  }, [hiResSrc]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={alt}
      onClick={onClose}
      className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-slate-950/85 p-4 backdrop-blur-sm"
    >
      <button
        type="button"
        onClick={onClose}
        aria-label="Close zoom view"
        className="fixed right-5 top-5 inline-flex h-10 w-10 items-center justify-center rounded-full bg-white/15 text-white transition hover:bg-white/25"
      >
        <X className="h-5 w-5" />
      </button>

      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90vh] flex-col items-center gap-3"
      >
        <img
          src={imgSrc}
          alt={alt}
          onError={() => {
            if (imgSrc !== src) setImgSrc(src);
          }}
          className="h-[min(80vh,calc(90vw*1.396))] w-auto max-w-[90vw] rounded-2xl object-contain shadow-2xl"
        />
        <div className="text-center">
          <div className="text-sm font-bold text-white">{alt}</div>
          {subtitle && <div className="mt-0.5 text-xs text-slate-300">{subtitle}</div>}
        </div>
      </div>
    </div>
  );
}

export function ZoomableCardImage({
  src,
  alt,
  subtitle,
  className = "mx-auto h-56 w-40 shrink-0 rounded-xl object-contain shadow-md sm:mx-0",
}: {
  src: string;
  alt: string;
  subtitle?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title={alt}
        className="group relative mx-auto shrink-0 self-start cursor-zoom-in rounded-xl focus:outline-none focus:ring-2 focus:ring-amber-500 sm:mx-0"
      >
        <img
          src={src}
          alt={alt}
          className={`${className} transition duration-200 group-hover:scale-[1.03]`}
        />
        <span className="pointer-events-none absolute bottom-2 right-2 inline-flex h-6 w-6 items-center justify-center rounded-full bg-slate-900/75 text-white opacity-0 shadow transition group-hover:opacity-100">
          <ZoomIn className="h-3.5 w-3.5" />
        </span>
      </button>

      {open && (
        <CardZoomModal
          src={src}
          alt={alt}
          subtitle={subtitle}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
