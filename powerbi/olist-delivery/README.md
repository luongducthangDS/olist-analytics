# Olist Delivery · Power BI

**96.470 đơn đã giao · 3 trang phân tích và 1 trang đối soát · 12/12 kịch bản DAX khớp SQL**

| Tổng quan giao hàng | Ưu tiên tuyến vận tải | Trải nghiệm khách hàng |
|---|---|---|
| [![Số đơn, tỷ lệ trễ và xu hướng theo tháng mua](screenshots/01-giao-hang.png)](screenshots/01-giao-hang.png) | [![Mười tuyến có số đơn trễ vượt nền cao nhất](screenshots/02-tuyen-van-tai.png)](screenshots/02-tuyen-van-tai.png) | [![Điểm đánh giá theo số ngày giao trễ](screenshots/03-trai-nghiem.png)](screenshots/03-trai-nghiem.png) |
| Xem khối lượng đơn và tỷ lệ trễ theo năm, tháng và vùng nhận. | Xếp tuyến theo số đơn trễ vượt nền trong cùng kỳ, với tối thiểu 100 đơn. | So sánh tỷ lệ 1–2 sao giữa các mức độ trễ trên phần đơn có đánh giá. |

[Ảnh trang đối soát](screenshots/04-doi-soat.png) · [File mở bằng Power BI Desktop](OlistDelivery.pbip)

## Kết quả và quyết định

- **Cao điểm vận hành.** 6.534/96.470 đơn đã giao trễ (6,77%). Ba tháng 11/2017, 02/2018 và 03/2018 có 21,6% khối lượng nhưng chiếm 48,3% đơn trễ. Đây là các giai đoạn cần ưu tiên khi lập kế hoạch năng lực vận chuyển.
- **Tuyến cần điều tra trước.** São Paulo → Rio de Janeiro có 1.152 đơn trễ trên 8.154 đơn (14,1%). So với tỷ lệ toàn mạng 6,77%, tuyến vượt nền khoảng 600 đơn trễ. Chỉ số là số trễ thực tế trừ số trễ kỳ vọng theo tỷ lệ nền cùng kỳ. Đây là thứ tự ưu tiên điều tra từ dữ liệu, chưa đo hiệu quả của biện pháp can thiệp.
- **Trải nghiệm.** Tỷ lệ 1–2 sao là 9,3% với các đơn đúng hạn hoặc sớm và 79,3% với các đơn trễ từ 8 ngày. Mẫu số của hai nhóm lần lượt là 89.443 và 2.781 đơn có đánh giá. Đây là liên hệ quan sát.

## Đối soát và giới hạn

1. DuckDB tạo bảng một dòng mỗi đơn đã giao, lấy đánh giá mới nhất. Fact nhúng có 5.358 tổ hợp **tháng mua × tuyến × nhóm trễ**. Các cột lưu số đếm và tổng điểm đủ để tái tính chỉ số khi lọc. Tệp báo cáo chỉ chứa các nhóm tổng hợp.
2. DAX tính tỷ lệ trên đúng mẫu số. Tỷ lệ trễ theo tháng ẩn khi có dưới 30 đơn. Tỷ lệ 1–2 sao ẩn khi có dưới 30 đơn có đánh giá. Tuyến là bang người bán của mặt hàng có giá cao nhất trong đơn và bang nhận, nên đây là tuyến đại diện khi đơn có nhiều người bán.
3. Sau khi refresh toàn bộ trong Power BI Desktop, **12/12 kịch bản khớp cả 9 chỉ số**. Kịch bản bao gồm cả năm và tháng xung đột cho nhóm rỗng, nhóm chỉ có hai đánh giá, và tổ hợp năm, vùng, độ trễ. Xếp hạng và số liệu tuyến cũng khớp SQL ở cả toàn danh mục (10 tuyến) và bộ lọc 2018 + Nordeste (9 tuyến đạt điều kiện).

[SQL kỳ vọng](validation.json) · [Kết quả Power BI Desktop](desktop-qa.json) · [DAX kiểm tra 12 kịch bản](qa-checks.dax) · [DAX kiểm tra thứ hạng tuyến](route-checks.dax)

## Mở báo cáo và tái lập

1. Tải hoặc clone repo. Giữ `OlistDelivery.pbip` và hai thư mục Report, SemanticModel cạnh nhau.
2. Mở `OlistDelivery.pbip` trong Power BI Desktop và chọn **Refresh** lần đầu. Power Query đọc fact đã nhúng, nên bước này không cần dữ liệu gốc hay thiết lập đường dẫn cá nhân.
3. Để tái tạo từ dữ liệu nguồn, chạy các lệnh dưới đây từ gốc repo sau khi cài các thư viện trong `requirements.txt`.

```bash
python scripts/get_data.py
python powerbi/olist-delivery/build.py
```

Nguồn dữ liệu và ghi công. [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) · [Kho dữ liệu công khai của Olist](https://github.com/olist/work-at-olist-data/tree/master/datasets)
