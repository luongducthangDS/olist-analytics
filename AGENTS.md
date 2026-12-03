@AGENTS.md

## 2026-12-03 · Olist Power BI cho hồ sơ TPBank DA

- Báo cáo ở `powerbi/olist-delivery/OlistDelivery.pbip` có ba trang phân tích giao hàng, tuyến vận tải, trải nghiệm và một trang đối soát. Bản PBIP sạch mở trong Power BI Desktop và refresh toàn bộ để nạp fact tổng hợp nhúng.
- Tái lập từ gốc repo bằng `python scripts/get_data.py` và `python powerbi/olist-delivery/build.py`. Dựng từ SQL cấp đơn, 96.470 đơn đã giao được tổng hợp thành 5.358 nhóm tháng mua, tuyến và độ trễ. Bản công khai bỏ định danh đơn và khách hàng. Đối soát SQL ở cấp đơn, còn DAX chạy trên fact tổng hợp.
- Power BI Desktop khớp 12/12 kịch bản, mỗi kịch bản chín chỉ số. Hai kiểm tra thứ hạng tuyến cũng khớp, toàn danh mục 10 tuyến và Nordeste năm 2018 có 9 tuyến đạt điều kiện. Số liệu, truy vấn và ảnh trong README của report.
- Dựng trên worktree riêng vì README trong checkout chính đang có chỉnh sửa chưa commit. Số liệu nguồn chỉ tính đơn giao thành công từ 09/2016 đến 08/2018. Tuyến đại diện dùng bang người bán của mặt hàng đắt nhất; tỷ lệ đánh giá là mô tả quan sát.
