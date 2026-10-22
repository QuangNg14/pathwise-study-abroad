## Ba ý cần nhớ

1. **Dự đoán phần chữ tiếp theo.** Mô hình đọc toàn bộ đoạn hội thoại (gọi là ngữ cảnh) rồi sinh ra từng mẩu chữ (token) có xác suất cao. Nó không có "hiểu biết" theo kiểu con người.
2. **Học từ dữ liệu đến một thời điểm.** Kiến thức của mô hình dừng ở lúc huấn luyện. Thông tin mới hơn chỉ có khi công cụ có tìm kiếm web hoặc khi bạn đưa tài liệu vào.
3. **Có yếu tố ngẫu nhiên.** Cùng một câu hỏi có thể cho câu trả lời khác nhau. Vì vậy nên lưu lại prompt tốt và kiểm tra kết quả mỗi lần.

## Hệ quả cho công việc

| Đặc điểm | Hệ quả | Cách xử lý |
|---|---|---|
| Sinh chữ trôi chảy | Sai mà nghe vẫn hợp lý | Kiểm chứng sự kiện và con số |
| Phụ thuộc ngữ cảnh | Thiếu bối cảnh thì trả lời chung chung | Đưa đủ bối cảnh và ví dụ |
| Giới hạn độ dài ngữ cảnh | Tài liệu quá dài có thể bị bỏ sót | Chia nhỏ, hỏi theo từng phần |
| Kiến thức có hạn cuối | Không biết thay đổi gần đây | Đưa nguồn mới, kiểm tra ngày |

## Token là gì?

Mô hình không đọc theo từ mà theo **token**, thường là một mẩu của từ. Tiếng Việt có dấu thường tốn nhiều token hơn tiếng Anh cho cùng một ý. Điều này ảnh hưởng đến độ dài tài liệu bạn đưa vào được trong một lần.

## "Ảo giác" (hallucination) không phải lỗi hiếm

Khi thiếu thông tin, mô hình vẫn sinh ra câu trả lời có hình thức đúng. Cách giảm rủi ro:

- Cho phép mô hình nói "không biết": "Nếu không chắc, hãy nói rõ là không chắc."
- Yêu cầu trả lời **chỉ dựa trên tài liệu bạn cung cấp**.
- Yêu cầu nêu nguồn, rồi tự mở nguồn đó ra kiểm tra.

> [!note] Công cụ thay đổi, nguyên tắc thì không
> Tên công cụ, tính năng và giá thay đổi liên tục. Khóa học này dạy cách làm việc với bất kỳ trợ lý AI nào: đặt vấn đề, đưa bối cảnh, kiểm chứng, bảo vệ dữ liệu và biến việc lặp lại thành quy trình.
