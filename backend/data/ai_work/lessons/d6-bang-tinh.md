## AI giúp gì với bảng tính

- **Viết công thức**: mô tả bằng lời, AI gợi ý công thức (ví dụ SUMIFS, XLOOKUP hoặc hàm tương đương trong công cụ bạn dùng).
- **Làm sạch dữ liệu**: chuẩn hóa ngày tháng, tách cột họ tên, xóa khoảng trắng thừa, đánh dấu dòng trùng.
- **Gợi ý biểu đồ**: loại biểu đồ nào hợp với câu hỏi của bạn.
- **Giải thích công thức có sẵn** mà bạn nhận lại từ người khác.

## Quy tắc vàng: không tin con số AI tự tính

Mô hình ngôn ngữ có thể tính sai, nhất là khi dữ liệu dài. Cách an toàn:

1. Để **bảng tính** làm phép tính, AI chỉ gợi ý công thức.
2. **Kiểm tra một tổng bằng tay** (hoặc bằng máy tính bỏ túi) trên một nhóm nhỏ dòng.
3. Đối chiếu **số dòng** trước và sau khi làm sạch: mất dòng nào, vì sao.

## Dữ liệu mẫu thay cho dữ liệu thật

Đừng dán bảng lương, danh sách khách hàng hay dữ liệu cá nhân vào công cụ AI công cộng. Hãy:

- Dán **tên cột và 3-5 dòng giả** có cùng định dạng để AI hiểu cấu trúc.
- Nhận công thức, rồi tự áp dụng trên dữ liệu thật trong bảng tính của bạn.

> [!example] Prompt mẫu
> "Bảng của tôi có các cột: Ngày (lẫn hai dạng 03/07/2026 và 2026-07-03), Khu vực, Doanh thu (có dấu chấm ngăn cách hàng nghìn). Viết các bước và công thức để chuẩn hóa ngày về một định dạng, chuyển Doanh thu sang số, rồi tính tổng doanh thu theo Khu vực. Giải thích từng công thức trong một câu."

## Ghi lại kiểm chứng

Mỗi khi báo cáo một con số, ghi chú ngắn: số này được tính bằng công thức nào, đã kiểm tra lại ở đâu. Thói quen này là nền tảng cho Lab tuần 3.
