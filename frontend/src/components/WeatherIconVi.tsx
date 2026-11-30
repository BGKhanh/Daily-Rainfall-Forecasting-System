import React from "react";
import { describeWmoCode } from "../utils/wmoVi";

interface WeatherIconViProps {
  code: number | null | undefined;
  size?: number;
}

export const WeatherIconVi: React.FC<WeatherIconViProps> = ({ code, size = 24 }) => {
  const meta = describeWmoCode(code);

  return (
    <span
      className="weather-icon-wrap"
      title={meta.labelVi}
      aria-label={meta.labelVi}
      style={{ color: meta.accent, width: size, height: size }}
    >
      {meta.symbol === "sun" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="4.5" />
          <path d="M12 2v2.5M12 19.5V22M4.93 4.93l1.77 1.77M17.3 17.3l1.77 1.77M2 12h2.5M19.5 12H22M4.93 19.07l1.77-1.77M17.3 6.7l1.77-1.77" />
        </svg>
      )}
      {meta.symbol === "partly-cloudy" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9">
          <circle cx="9.5" cy="8.5" r="3" />
          <path d="M9.5 3v1.3M4 8.5h1.3M5.6 4.6l.9.9M13.4 4.6l-.9.9" />
          <path d="M7.5 19h9a3.5 3.5 0 0 0 .4-6.98A4.8 4.8 0 0 0 7.6 10.6 3.7 3.7 0 0 0 7.5 19Z" fill="rgba(255,255,255,0.65)" />
        </svg>
      )}
      {meta.symbol === "cloud" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9">
          <path d="M6.5 18.5h10.5a4 4 0 0 0 .5-7.97A5.5 5.5 0 0 0 6.8 9.2 4.2 4.2 0 0 0 6.5 18.5Z" />
        </svg>
      )}
      {meta.symbol === "fog" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9">
          <path d="M4 9h16M3 13h18M5 17h14" strokeLinecap="round" />
        </svg>
      )}
      {meta.symbol === "drizzle" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9">
          <path d="M6.5 15h10.5a3.5 3.5 0 0 0 .4-6.97A5 5 0 0 0 7.5 7 3.8 3.8 0 0 0 6.5 15Z" />
          <path d="M8.5 18.5v2M12.5 18.5v2M16.5 18.5v2" strokeLinecap="round" />
        </svg>
      )}
      {meta.symbol === "rain" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9">
          <path d="M6.5 14.5h10.5a3.5 3.5 0 0 0 .4-6.97A5 5 0 0 0 7.5 6.5 3.8 3.8 0 0 0 6.5 14.5Z" />
          <path d="M8 17.5l-1 3.5M12.5 17.5l-1 3.5M17 17.5l-1 3.5" strokeLinecap="round" />
        </svg>
      )}
      {meta.symbol === "storm" && (
        <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9">
          <path d="M6.5 14.5h10.5a3.5 3.5 0 0 0 .4-6.97A5 5 0 0 0 7.5 6.5 3.8 3.8 0 0 0 6.5 14.5Z" />
          <path d="M13 14.5l-2.5 4h3L11.5 22" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
    </span>
  );
};
