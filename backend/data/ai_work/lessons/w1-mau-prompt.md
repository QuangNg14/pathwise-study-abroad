## 1. Học qua ví dụ mẫu (few-shot)

Đưa 2-5 ví dụ gồm đầu vào và đầu ra mong muốn, rồi đưa trường hợp mới. Hữu ích khi cần phân loại hoặc giữ đúng định dạng.

> [!example] Phân loại phản hồi khách hàng
> "Phân loại phản hồi vào một trong các nhóm: Giao hàng, Chất lượng, Thanh toán, Khác.
> Ví dụ: 'Đơn tới trễ 3 ngày' thuộc Giao hàng. 'Áo bị phai màu sau một lần giặt' thuộc Chất lượng.
> Phân loại: 'Tôi bị trừ tiền hai lần'"

## 2. Từng bước (step by step)

Với bài toán nhiều bước, yêu cầu AI liệt kê các bước trước khi đưa kết luận, rồi **bạn** kiểm tra từng bước. Cách này giúp phát hiện chỗ sai thay vì chỉ thấy đáp án cuối.

## 3. Phê bình và sửa (critique and revise)

1. Yêu cầu bản nháp.
2. Yêu cầu AI tự chấm bản nháp theo tiêu chí cụ thể của bạn (ví dụ: rõ mục đích, dưới 150 từ, không hứa hẹn ngoài phạm vi).
3. Yêu cầu sửa theo các điểm đã chấm.

Tiêu chí phải do **bạn** đặt. Nếu để AI tự chọn tiêu chí, nó thường khen chính mình.

## 4. Hội đồng nhiều vai (persona panel)

"Hãy đọc bản kế hoạch này dưới góc nhìn của: kế toán, khách hàng và trưởng phòng pháp chế. Mỗi người nêu 2 rủi ro." Cách này giúp bạn thấy điểm mù, nhưng đây vẫn là góc nhìn mô phỏng, không thay cho ý kiến của người thật.

## Chọn mẫu nào?

| Việc cần làm | Mẫu phù hợp |
|---|---|
| Giữ đúng định dạng, phân loại | Ví dụ mẫu (few-shot) |
| Tính toán, lập luận | Từng bước, rồi tự kiểm tra |
| Nâng chất lượng bản viết | Phê bình và sửa |
| Tìm rủi ro, điểm mù | Hội đồng nhiều vai |

## Thực hành

Làm **Lab tuần 1**: chạy ít nhất hai vòng phê bình và sửa cho một tài liệu thật của bạn, với tiêu chí do bạn đặt trước.
