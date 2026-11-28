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
            <h3>Ranh giới hành chính &amp; Biển đảo Việt Nam</h3>
            <p>
              Ranh giới <strong>34</strong> tỉnh/thành phố và <strong>709</strong> phường đô thị sau sắp xếp đơn vị hành chính 2025 sử dụng bộ dữ liệu{" "}
              <strong>thanglequoc/vietnamese-provinces-database</strong> (giấy phép <strong>MIT</strong>). Ranh giới Quần đảo Hoàng Sa và Quần đảo Trường Sa sử dụng bộ dữ liệu{" "}
              <strong>nguyenduy1133/Free-GIS-Data</strong> (Nguyễn Duy Liêm, 2025).
            </p>
          </article>

          <article className="v2-info-card">
            <h3>Khái niệm điểm lưới mô hình (Model Point / Grid Cell)</h3>
            <p>
              Mỗi tỉnh/thành, phường đô thị hoặc đặc khu hải đảo được ghép vào tâm <strong>ô lưới khí tượng gần nhất (model point)</strong> của từng mô hình thay vì đặt hàng trăm trạm đo vật lý ngoài thực địa. Những đơn vị ở cùng một ô lưới sẽ dùng chung chuỗi khí tượng đại diện cho khu vực đó.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>Bản đồ nền &amp; Công nghệ hiển thị</h3>
            <p>
              Đường bờ biển và ranh giới quốc gia lân cận sử dụng dữ liệu công khai Natural Earth tỷ lệ 1:10 triệu (Public Domain). Bản đồ tương tác dựng hoàn toàn bằng{" "}
              <strong>MapLibre GL JS</strong> và định dạng <strong>TopoJSON</strong> trực tiếp trên trình duyệt.
            </p>
          </article>
        </div>
      </section>
    </div>
  );
};
