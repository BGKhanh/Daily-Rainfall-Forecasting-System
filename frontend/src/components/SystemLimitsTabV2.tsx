import React from "react";
import { VI } from "../i18n/vi";
import type { HealthV2Response } from "../types/v2";
import { formatFullDateVi } from "../utils/wmoVi";

interface SystemLimitsTabV2Props {
  health: HealthV2Response | null;
}

export const SystemLimitsTabV2: React.FC<SystemLimitsTabV2Props> = ({ health }) => {
  return (
    <div className="v2-info-page">
      <section className="v2-card">
        <h2>{VI.limits.title}</h2>
        <p className="v2-lead">{VI.limits.intro}</p>

        <div className="v2-info-grid">
          <article className="v2-info-card">
            <h3>1. Độ phân giải lưới số liệu</h3>
            <p>
              Số liệu lịch sử và dự báo được nội suy theo ô lưới khí tượng toàn cầu (khoảng 9–28 km tùy mô hình), phản ánh xu thế chung của khu vực. Mưa dông cục bộ quy mô nhỏ trong đô thị có thể chênh lệch so với trạm đo mưa đặt tại điểm.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>2. Phạm vi dữ liệu hiện có</h3>
            <p>
              Chuỗi quan trắc tái phân tích lịch sử bao phủ từ{" "}
              <strong>{formatFullDateVi(health?.history_start_date)}</strong> đến{" "}
              <strong>{formatFullDateVi(health?.history_end_date)}</strong>, cùng chuỗi dự báo{" "}
              <strong>{formatFullDateVi(health?.forecast_start_date)}</strong> đến{" "}
              <strong>{formatFullDateVi(health?.forecast_end_date)}</strong> và chất lượng không khí từ{" "}
              <strong>{formatFullDateVi(health?.aq_start_date)}</strong>.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>3. Độ trễ tái phân tích &amp; ước tính gần nhất</h3>
            <p>
              Chuỗi lưu trữ lịch sử chính thức thường có độ trễ 2–5 ngày để hoàn tất hiệu chỉnh vệ tinh và trạm mặt đất. Những ngày gần đây nhất trước hôm nay có thể được hiển thị dưới dạng “Ước tính mô hình” cho đến khi bản lưu trữ hoàn thiện.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>4. Hải đảo &amp; vùng ven biển</h3>
            <p>
              Đặc khu Hoàng Sa, Đặc khu Trường Sa và các xã/phường ven biển sử dụng điểm lưới biển gần nhất để bảo toàn tính liên tục khí tượng hải đảo thay vì lấy nhầm ô đất liền ở xa.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>5. Đối chiếu địa danh trước và sau sáp nhập</h3>
            <p>
              Hệ thống đang quản lý{" "}
              <strong>{health?.admin_units_count ?? 745}</strong> đơn vị hành chính (gồm{" "}
              <strong>{health?.provinces_and_islands_count ?? 36}</strong> tỉnh/thành phố và đặc khu hải đảo,{" "}
              <strong>{health?.wards_count ?? 709}</strong> phường đô thị) cùng{" "}
              <strong>{health?.aliases_count ?? 15637}</strong> tên gọi lịch sử để hỗ trợ tra cứu địa chỉ cũ thuận tiện.
            </p>
          </article>

          <article className="v2-info-card">
            <h3>6. Không sử dụng thay thế cảnh báo khẩn cấp</h3>
            <p>
              Thông tin trên ứng dụng chỉ phục vụ tham khảo dân sinh và nghiên cứu khí hậu. Khi có bão, áp thấp nhiệt đới hoặc ngập lụt, vui lòng theo dõi bản tin chính thức từ Trung tâm Dự báo Khí tượng Thủy văn Quốc gia.
            </p>
          </article>
        </div>
      </section>
    </div>
  );
};
