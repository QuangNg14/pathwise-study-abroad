## Khi nhận lại một công thức hoặc câu truy vấn từ người khác

AI rất hữu ích để **giải thích** những gì bạn chưa hiểu, ví dụ một công thức lồng nhiều hàm hoặc một câu SQL dài.

> [!example] Prompt mẫu
> "Giải thích câu SQL dưới đây cho người mới học: nó lấy dữ liệu từ bảng nào, lọc gì, nhóm theo gì, và mỗi dòng kết quả nghĩa là gì. Sau đó chỉ ra những chỗ có thể gây kết quả sai."

## Sửa lỗi: viết phép kiểm tra trước, sửa sau

1. Mô tả **kết quả đúng mong đợi** cho một ví dụ nhỏ mà bạn tự tính được.
2. Yêu cầu AI tìm lỗi và đề xuất cách sửa.
3. Chạy câu đã sửa trên ví dụ nhỏ, so với kết quả mong đợi.
4. Chỉ khi khớp mới chạy trên dữ liệu thật.

## Lỗi SQL hay gặp mà AI có thể giúp phát hiện

- **JOIN nhân bản dòng**: tổng doanh thu bị tính lặp khi nối với bảng có nhiều dòng tương ứng.
- **So sánh với NULL**: điều kiện `= NULL` không bao giờ đúng, phải dùng `IS NULL`.
- **Lọc sau khi nhóm**: điều kiện trên giá trị tổng hợp phải dùng `HAVING`, không phải `WHERE`.

```sql
-- Đếm đơn đã hoàn tất theo khách hàng, chỉ giữ khách có từ 3 đơn trở lên
SELECT customer_id, COUNT(*) AS so_don
FROM orders
WHERE status = 'completed'
GROUP BY customer_id
HAVING COUNT(*) >= 3;
```

> [!warning] Dữ liệu và quyền truy cập
> Không dán chuỗi kết nối, mật khẩu hoặc dữ liệu khách hàng thật khi hỏi AI về SQL. Cấu trúc bảng (tên cột, kiểu dữ liệu) và vài dòng dữ liệu giả là đủ.
