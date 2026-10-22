import { ImageResponse } from "next/og";
import { SITE_NAME } from "@/lib/site";

export const alt = "Pathwise Prep: Interview prep with a plan, from resume to offer";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: "80px",
          background: "linear-gradient(135deg, #0b1f18 0%, #0f8a63 100%)",
          color: "#ffffff",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "24px" }}>
          <svg width="96" height="96" viewBox="0 0 32 32">
            <rect width="32" height="32" rx="6" fill="#ffffff" fillOpacity="0.12" />
            <g transform="translate(6.4 6.4) scale(0.8)" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="square">
              <path d="M4 19h5v-5h5V9h5" />
              <rect x="16.5" y="3.5" width="4" height="4" fill="#fff" stroke="none" />
            </g>
          </svg>
          <div style={{ fontSize: 56, fontWeight: 700 }}>{SITE_NAME}</div>
        </div>
        <div style={{ marginTop: 48, fontSize: 64, fontWeight: 700, lineHeight: 1.1, maxWidth: 960 }}>
          Interview prep with a plan, from resume to offer
        </div>
        <div style={{ marginTop: 28, fontSize: 30, opacity: 0.85 }}>
          Resumes, company research, practice questions and AI mock interviews
        </div>
      </div>
    ),
    size,
  );
}
