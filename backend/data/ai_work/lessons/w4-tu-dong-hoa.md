## Tự động hóa ở mức người dùng văn phòng

Các nền tảng tự động hóa không cần lập trình, hoặc vài dòng script trong bảng tính, có thể nối các bước lại với nhau: nhận email có từ khóa, lưu tệp đính kèm vào thư mục, ghi một dòng vào bảng tính, gửi nhắc việc. Một số quy trình có thêm bước gọi AI để tóm tắt hoặc phân loại.

## Khi nào nên tự động hóa

- Việc **lặp lại thường xuyên** (hằng ngày hoặc hằng tuần).
- Các bước **rõ ràng, ít ngoại lệ**.
- Sai sót **dễ phát hiện và dễ sửa**.

## Khi nào chưa nên

- Việc có **dữ liệu nhạy cảm** mà công cụ tự động hóa chưa được nơi làm việc phê duyệt.
- Kết quả được **gửi thẳng ra ngoài** (cho khách hàng, cơ quan) mà không có người duyệt.
- Bạn **chưa làm tay đủ nhiều lần** để biết các trường hợp ngoại lệ.

## Nguyên tắc "con người trong vòng lặp"

Với bất kỳ bước nào có AI, giữ một điểm **người duyệt** trước khi kết quả tạo ra tác động thật: gửi đi, thanh toán, thay đổi dữ liệu chính.

## Bắt đầu nhỏ

1. Vẽ quy trình hiện tại thành 5-10 bước.
2. Đánh dấu bước tốn thời gian nhất và bước dễ sai nhất.
3. Thử hỗ trợ **một** bước bằng mẫu prompt hoặc một tự động hóa nhỏ.
4. Chạy song song với cách cũ trong một đến hai tuần, so sánh kết quả.

> [!note] Dành cho người học kỹ thuật
> Nếu bạn lập trình, các "agent" có thể gọi công cụ và thực hiện nhiều bước liên tiếp. Nguyên tắc vẫn vậy: quyền tối thiểu, nhật ký đầy đủ, và có người duyệt trước các hành động không thể hoàn tác.
