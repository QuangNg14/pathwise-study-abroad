"use client";

import { useEffect } from "react";
import { captureFirstTouch } from "@/lib/acquisition";

export function FirstTouchCapture() {
  useEffect(() => {
    try {
      captureFirstTouch(window.localStorage, window.location.href, document.referrer);
    } catch {
      // Storage can be unavailable (private mode, blocked cookies); attribution is best effort.
    }
  }, []);
  return null;
}
