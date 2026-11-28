import React from "react";
import { VI } from "../i18n/vi";
import type { HealthV2Response } from "../types/v2";
import { formatFullDateVi } from "../utils/wmoVi";

interface SystemLimitsTabV2Props {
  health: HealthV2Response | null;
}

export const SystemLimitsTabV2: React.FC<SystemLimitsTabV2Props> = ({ health }) => {
  const aliasesCountText = (health?.aliases_count ?? 15633).toLocaleString("vi-VN");

  return (
    <div className="v2-info-page">
      <section className="v2-card">
        <h2>{VI.limits.title}</h2>
        <p className="v2-lead">{VI.limits.intro}</p>

        <div className="v2-info-grid">
          <article className="v2-info-card">
            <h3>1. Độ phân giải lưới thời tiết &amp; CAMS AQI</h3>
            <p>
              Số liệu thời tiết được nội suy trên ô lưới toàn cầu (~<strong>9–28 km</strong> tùy mô hình ECMWF IFS / NOAA GFS), còn chất lượng không khí CAMS có độ phân giải thô hơn khoảng{" "}
              <strong>~40 km (0,4°)</strong>. Mưa dông cục bộ quy mô nhỏ trong đô thị có thể chênh lệch so với trạm đo mưa đặt tại điểm.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>2. Phạm vi dữ liệu lịch sử &amp; theo giờ</h3>
            <p>
              Chuỗi lịch sử <strong>25 năm lưu tổng hợp theo ngày (Daily)</strong> từ{" "}
              <strong>{formatFullDateVi(health?.history_start_date)}</strong> đến{" "}
              <strong>{formatFullDateVi(health?.history_end_date)}</strong>; dữ liệu <strong>theo giờ (24 giờ) chỉ phục vụ cho ngày hiện tại</strong>. Dự báo 7 ngày bao phủ{" "}
              <strong>{formatFullDateVi(health?.forecast_start_date)}</strong> đến{" "}
              <strong>{formatFullDateVi(health?.forecast_end_date)}</strong> và chất lượng không khí từ{" "}
              <strong>{formatFullDateVi(health?.aq_start_date)}</strong>.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>3. Độ trễ tái phân tích ERA5 (~7 ngày)</h3>
            <p>
              Chuỗi tái phân tích ERA5 chính thức có độ trễ khoảng <strong>~7 ngày</strong> để hoàn tất hiệu chỉnh vệ tinh và trạm mặt đất. Những ngày gần đây nhất trước hôm nay có thể hiển thị dưới dạng “Ước tính mô hình” cho đến khi bản lưu trữ hoàn thiện.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>4. Hải đảo &amp; vùng ven biển</h3>
            <p>
              Đặc khu Hoàng Sa, Đặc khu Trường Sa và các xã/phường ven biển sử dụng điểm lưới biển gần nhất để bảo toàn tính liên tục khí tượng hải đảo thay vì lấy nhầm ô đất liền ở xa.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>5. Đối chiếu 34 tỉnh thành, 709 phường &amp; đơn vị cấp xã</h3>
            <p>
              Hệ thống quản lý <strong>{health?.admin_units_count ?? 745}</strong> đơn vị (gồm{" "}
              <strong>{health?.provinces_and_islands_count ?? 36}</strong> tỉnh/thành phố và đặc khu hải đảo,{" "}
              <strong>{health?.wards_count ?? 709}</strong> phường đô thị) cùng{" "}
              <strong>{aliasesCountText}</strong> tên gọi cũ. Các xã ngoài 709 phường đô thị được hiển thị và tổng hợp theo tỉnh/thành phố chủ quản sau sáp nhập 2025.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>6. Không thay thế bản tin cảnh báo thiên tai</h3>
            <p>
              Thông tin trên ứng dụng chỉ phục vụ tham khảo dân sinh và nghiên cứu khí hậu. Khi có bão, áp thấp nhiệt đới hoặc ngập lụt, vui lòng theo dõi bản tin chính thức từ Trung tâm Dự báo Khí tượng Thủy văn Quốc gia.
            </p>
          </article>
        </div>
      </section>
    </div>
  );
};
