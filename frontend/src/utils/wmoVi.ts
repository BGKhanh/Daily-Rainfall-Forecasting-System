export interface WmoMeta {
  labelVi: string;
  symbol: "sun" | "partly-cloudy" | "cloud" | "fog" | "drizzle" | "rain" | "storm";
  accent: string;
}

export function describeWmoCode(code: number | null | undefined): WmoMeta {
  if (code === null || code === undefined) {
    return { labelVi: "Chưa rõ", symbol: "cloud", accent: "#64748b" };
  }
  if (code === 0) {
    return { labelVi: "Trời quang", symbol: "sun", accent: "#d97706" };
  }
  if (code === 1 || code === 2) {
    return { labelVi: "Ít mây", symbol: "partly-cloudy", accent: "#d97706" };
  }
  if (code === 3) {
    return { labelVi: "Nhiều mây", symbol: "cloud", accent: "#64748b" };
  }
  if (code === 45 || code === 48) {
    return { labelVi: "Sương mù", symbol: "fog", accent: "#64748b" };
  }
  if (code >= 51 && code <= 57) {
    return { labelVi: "Mưa phùn", symbol: "drizzle", accent: "#0284c7" };
  }
  if ((code >= 61 && code <= 67) || (code >= 80 && code <= 82)) {
    if (code === 65 || code === 82) {
      return { labelVi: "Mưa to", symbol: "rain", accent: "#0369a1" };
    }
    if (code === 63 || code === 81) {
      return { labelVi: "Mưa vừa", symbol: "rain", accent: "#0284c7" };
    }
    return { labelVi: "Mưa rào nhẹ", symbol: "drizzle", accent: "#0ea5e9" };
  }
  if (code >= 95) {
    return { labelVi: "Mưa dông", symbol: "storm", accent: "#4338ca" };
  }
  return { labelVi: "Có mây", symbol: "cloud", accent: "#64748b" };
}

export function formatShortDateVi(isoDate: string | null | undefined): string {
  if (!isoDate) return "--/--";
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}`;
}

export function formatFullDateVi(isoDate: string | null | undefined): string {
  if (!isoDate) return "--/--/----";
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function formatNum(
  val: number | null | undefined,
  digits = 1,
  fallback = "--"
): string {
  if (val === null || val === undefined || Number.isNaN(val)) {
    return fallback;
  }
  return val.toFixed(digits);
}

export function unitTypeLabelVi(unitType: string): string {
  switch (unitType) {
    case "province":
      return "Tỉnh / Thành phố";
    case "island":
      return "Đặc khu hải đảo";
    case "ward":
      return "Phường / Đô thị";
    default:
      return "Đơn vị hành chính";
  }
}
