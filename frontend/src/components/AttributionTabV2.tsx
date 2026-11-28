import React from "react";
import { VI } from "../i18n/vi";

export const AttributionTabV2: React.FC = () => {
  return (
    <div className="v2-info-page">
      <section className="v2-card">
        <h2>{VI.attribution.title}</h2>
        <p className="v2-lead">{VI.attribution.intro}</p>

        <div className="v2-info-grid">
          <article className="v2-info-card">
            <h3>Dữ liệu khí tượng &amp; Chất lượng không khí</h3>
            <p>
              Số liệu lịch sử (ERA5 tái phân tích), dự báo thời tiết (ECMWF IFS, NOAA GFS) và thành phần khí quyển/bụi mịn (CAMS Toàn cầu) được cung cấp qua hạ tầng Open-Meteo theo giấy phép{" "}
              <strong>CC-BY 4.0</strong> (từ các nguồn dữ liệu gốc của ECMWF, Copernicus C3S/CAMS và NOAA).
            </p>
          </article>

          <article className="v2-info-card">
            <h3>Ranh giới hành chính Việt Nam</h3>
            <p>
              Ranh giới hành chính được chuẩn hóa từ bộ dữ liệu GADM v4.1 phục vụ mục đích hiển thị bản đồ và tổng hợp theo lộ trình sắp xếp còn 34 đơn vị cấp tỉnh cùng hai đặc khu Hoàng Sa và Trường Sa.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>Bản đồ nền khu vực</h3>
            <p>
              Đường bờ biển và ranh giới quốc gia lân cận sử dụng dữ liệu công khai Natural Earth tỷ lệ 1:10 triệu (thuộc phạm vi sử dụng công cộng — Public Domain).
            </p>
          </article>

          <article className="v2-info-card">
            <h3>Thư viện hiển thị bản đồ</h3>
            <p>
              Bản đồ tương tác được dựng hoàn toàn bằng <strong>MapLibre GL JS</strong> và định dạng nén <strong>TopoJSON</strong> chạy trực tiếp trên trình duyệt, không phụ thuộc dịch vụ bản đồ trả phí.
            </p>
          </article>
        </div>
      </section>
    </div>
  );
};
