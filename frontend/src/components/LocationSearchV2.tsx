import React, { useEffect, useRef, useState } from "react";
import { searchLocationsV2 } from "../api/v2Client";
import { VI } from "../i18n/vi";
import type { LocationSearchItem, SearchMode } from "../types/v2";
import { unitTypeLabelVi } from "../utils/wmoVi";

interface LocationSearchV2Props {
  selectedUnit: LocationSearchItem | null;
  onSelectUnit: (unit: LocationSearchItem) => void;
}

const QUICK_PRESETS: Array<{ label: string; query: string }> = [
  { label: "Hà Nội", query: "Thành phố Hà Nội" },
  { label: "TP. Hồ Chí Minh", query: "Thành phố Hồ Chí Minh" },
  { label: "Đà Nẵng", query: "Thành phố Đà Nẵng" },
  { label: "Hoàng Sa", query: "Hoàng Sa" },
  { label: "Trường Sa", query: "Trường Sa" },
];

export const LocationSearchV2: React.FC<LocationSearchV2Props> = ({
  selectedUnit,
  onSelectUnit,
}) => {
  const [mode, setMode] = useState<SearchMode>("post_merger");
  const [query, setQuery] = useState<string>("");
  const [results, setResults] = useState<LocationSearchItem[]>([]);
  const [open, setOpen] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onDocClick = (evt: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(evt.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const trimmed = query.trim();
    const timer = window.setTimeout(async () => {
      if (!open && trimmed.length === 0) return;
      setLoading(true);
      try {
        const res = await searchLocationsV2(trimmed, mode, 16, controller.signal);
        setResults(res.results);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setResults([]);
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query, mode, open]);

  const handleQuickSelect = async (presetQuery: string) => {
    try {
      const res = await searchLocationsV2(presetQuery, "post_merger", 5);
      if (res.results.length > 0) {
        onSelectUnit(res.results[0]);
        setOpen(false);
      }
    } catch {
      // Ignore transient errors on preset click
    }
  };

  return (
    <div className="v2-search-box" ref={containerRef}>
      <div className="v2-search-top">
        <span className="v2-section-kicker">{VI.search.label}</span>
        <div className="v2-mode-switch" role="group" aria-label="Chế độ tra cứu địa danh">
          <button
            type="button"
            className={`v2-mode-btn ${mode === "post_merger" ? "is-active" : ""}`}
            onClick={() => {
              setMode("post_merger");
              setOpen(true);
            }}
          >
            {VI.search.modeNew}
          </button>
          <button
            type="button"
            className={`v2-mode-btn ${mode === "pre_merger" ? "is-active" : ""}`}
            onClick={() => {
              setMode("pre_merger");
              setOpen(true);
            }}
          >
            {VI.search.modeOld}
          </button>
        </div>
      </div>

      <div className="v2-search-input-wrap">
        <input
          type="search"
          className="v2-search-input"
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          placeholder={
            mode === "post_merger" ? VI.search.placeholderNew : VI.search.placeholderOld
          }
          aria-label={VI.search.label}
        />

        {open && (
          <div className="v2-search-dropdown" role="listbox" aria-label="Kết quả tìm kiếm">
            {loading && <div className="v2-search-empty">{VI.search.searching}</div>}
            {!loading && results.length === 0 && (
              <div className="v2-search-empty">{VI.search.noResults}</div>
            )}
            {!loading &&
              results.map((item, idx) => {
                const isSelected =
                  selectedUnit?.unit_id === item.unit_id && !item.legacy_name_vi;
                return (
                  <button
                    key={`${item.unit_id}-${item.legacy_name_vi ?? "cur"}-${idx}`}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    className={`v2-search-option ${isSelected ? "is-selected" : ""}`}
                    onClick={() => {
                      onSelectUnit(item);
                      setQuery(
                        item.legacy_name_vi
                          ? `${item.legacy_name_vi} → ${item.name_vi}`
                          : item.name_vi
                      );
                      setOpen(false);
                    }}
                  >
                    <div className="v2-search-opt-main">
                      <span className="v2-search-opt-name">
                        {item.legacy_name_vi ? (
                          <>
                            <strong>{item.legacy_name_vi}</strong>
                            <span className="v2-arrow-sep"> → </span>
                            <span>{item.name_vi}</span>
                          </>
                        ) : (
                          item.name_vi
                        )}
                      </span>
                      <span
                        className={`v2-badge ${
                          item.is_island ? "v2-badge-island" : "v2-badge-unit"
                        }`}
                      >
                        {item.is_island ? VI.search.islandBadge : unitTypeLabelVi(item.unit_type)}
                      </span>
                    </div>
                    <div className="v2-search-opt-sub">
                      {item.parent_province_name_vi && (
                        <span>Thuộc {item.parent_province_name_vi}</span>
                      )}
                      {item.mapping_note && <span>{item.mapping_note}</span>}
                    </div>
                  </button>
                );
              })}
          </div>
        )}
      </div>

      <div className="v2-quick-presets">
        <span className="v2-quick-label">{VI.search.quickTitle}:</span>
        {QUICK_PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            className="v2-preset-chip"
            onClick={() => handleQuickSelect(preset.query)}
          >
            {preset.label}
          </button>
        ))}
      </div>
    </div>
  );
};
