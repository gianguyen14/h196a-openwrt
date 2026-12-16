# H196A V9 — đối chiếu năm bản NAND, 15/12/2026

**C10 và C18 có cùng DTB với firmware cập nhật C8_VN1.** Năm bản dump củng cố lựa chọn phần cứng cho bản thử RAM. Dữ liệu giữa các phiên bản khác nhau ở header, vùng hiệu chuẩn và phần sau rootfs. Chưa có cơ sở phát hành một file cài web dùng chung.

## Dữ liệu và kết quả

Hai ZIP chứa năm ảnh NAND, mỗi ảnh 134.217.728 byte (128 MiB). Đã đọc toàn bộ và kiểm tra CRC của ZIP. Mỗi ảnh có hai slot dung lượng 25 MiB bắt đầu ở `0x00700000` và `0x02000000`. Cả 10 slot có model ZXHN H196AV9, marker 32 byte, CRC kernel và hai CRC uImage hợp lệ. Địa chỉ load và entry trong uImage **stock** đều là `0x40008000`. Đây không phải kết quả xác minh địa chỉ nạp image RAM OpenWrt.

| Phiên bản VN1 | Header A | Header B | CRC thứ hai của header A / B | Vùng 2,4 GHz | Ghi nhận |
|---|---|---|---|---|---|
| C3 | `0x01580000` | `0x02e80000` | Sai / đúng | Trống | Cả khối 128 KiB tại vị trí dự kiến là FF |
| C5 | `0x015c0000` | `0x02ec0000` | Sai / đúng | Có marker | Bốn khối sau hai slot có dữ liệu |
| C6 | `0x015c0000` | `0x02ec0000` | Sai / đúng | Có marker | Rootfs liên tục khớp CRC ở cả hai slot |
| C10 | `0x01800000` | `0x030e0000` | Sai / đúng | Có marker | Rootfs A lệch một khối 128 KiB |
| C18 | `0x019a0000` | `0x032a0000` | Đúng / đúng | Có marker | Có thêm 640 KiB giống nhau sau rootfs ở cả hai slot |

- **Header và dự phòng.** CRC thứ nhất đúng cả 10 slot. Trường địa chỉ A của C3, C5, C6 và C10 là 0 và CRC thứ hai không khớp. Không suy ra slot đó có thể phục hồi. Hai slot trong mỗi dump có cùng số thứ tự. Chỉ dựa vào trường này sẽ không xác định được slot đã boot. Bộ bảo vệ nâng cấp giữ nguyên điều kiện từ chối trường hợp mơ hồ.
- **C10.** CRC rootfs A sai nếu đọc liên tục. Trong bộ nhớ phân tích, bỏ qua đúng khối `[0x01000000, 0x01020000)` cho kết quả khớp CRC riêng của A và trùng từng byte với B. Không sửa dump. File không kèm OOB riêng cho từng trang nên chưa phân biệt được bad block vật lý và đặc điểm quá trình đọc. Không áp dụng vị trí này cho máy khác.
- **C18.** Khoảng sau rootfs dài 655.360 byte ở cả hai slot, có chuỗi phiên bản U-Boot 2013.04. Chưa xác định vai trò đoạn này trong quá trình cập nhật. Không coi đây là vùng trống để đặt overlay. Bản C5 cũng cho thấy phần trên 57 MiB không phải lúc nào cũng trống.
- **Wi-Fi và MAC.** Cả năm bản có marker MT7663 tại `wifi + 0x20000`. Bốn bản có marker MT7603 tại `wifi + 0`. C3 cần xác minh nguồn hiệu chuẩn 2,4 GHz trên bo. Không sao chép dữ liệu RF giữa các máy. Cấu trúc bản ghi sáu byte tại `tag + 0x1e` nhất quán trên cả năm ảnh. Cần so với tem và giá trị runtime trước khi kết luận ánh xạ MAC.
- **DTB.** DTB của hai slot trên từng máy trùng nhau. C10 và C18 trùng từng byte với DTB 6.534 byte lấy từ gói C8 ở `0x2f5c04`. C3, C5, C6 cùng một DTB 6.538 byte. So sánh DTS bằng DTC 1.7.2 chỉ thấy UART thứ hai tại `0x94405000` chuyển từ tắt sang bật trên nhóm C8/C10/C18. UART chính tại `0x94404000` đều bật. Giữ UART thứ hai tắt trong bản thử.
- **Nhận diện slot.** Hàm C `zte_probe_slot` tại commit `867899c` được biên dịch với thiết bị nhớ giả chỉ đọc. Hàm nhận 6/10 header, loại 4 header A sai CRC thứ hai và không nhận nhầm bất kỳ slot stock nào là OpenWrt. Kết quả trùng bộ đọc Python độc lập. Thử nghiệm không chạy nhân Linux trên bo, không mô phỏng ECC, không có bản đồ bad block và không thử ghi flash.

**Phạm vi phiên bản.** Commit `4c000e4` đến sau phép đo đã thay đổi điều kiện nhận diện header. Số 6/10 chỉ áp dụng cho bộ dò tại `867899c`. Các giá trị CRC trong bảng là số đo của bộ đọc Python. Ngày 16/12 đã [chạy lại 10 slot với bộ dò mới](VM-web-2026-12-16.md). Bộ dò nhận cả 10 header, không nhận nhầm slot stock nào là OpenWrt. Full RAM vẫn dùng phân vùng cố định chỉ đọc. Không dùng kết quả này để kết luận slot nào khởi động hoặc phục hồi được.

## Kiểm tra lại

Để tái hiện đúng phép đo cũ, dùng mã nguồn tại commit `867899c`. Dùng Python 3 và trình biên dịch C trên Linux little-endian. Hai lệnh dưới đây chỉ đọc ZIP. Lệnh thứ hai biên dịch phần dò slot của driver trong thư mục tạm.

```sh
python3 scripts/audit-nand.py /path/to/Dump_H196A_C3_C5_C6_C10.zip /path/to/H196A_c18_full_128m_flash.zip
python3 scripts/test-nand-probe.py /path/to/Dump_H196A_C3_C5_C6_C10.zip /path/to/H196A_c18_full_128m_flash.zip
```

[Kết quả đã lọc](nand-observations.json) chỉ gồm cấu trúc, phiên bản, kết quả kiểm tra và hash DTB chung. Giữ ZIP, nội dung NAND, thông tin tài khoản, MAC, serial và dữ liệu RF ngoài repo.

## Tác động tới thử nghiệm

Ưu tiên [R0 rồi full RAM](RAM-validation.md) trên đúng bo, không ghi NAND. Năm dump chưa cung cấp bản đồ RAM trống khi boot, xác nhận web OEM chấp nhận file, kết quả chạy Ethernet/Wi-Fi, phép thử khôi phục hoặc độ ổn định. Các tiêu chí này vẫn mở trong [goal.md](../goal.md).
