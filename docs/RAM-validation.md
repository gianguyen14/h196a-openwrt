# H196A V9 — kiểm tra bản RAM ngày 15/12/2026

## Hai bản RAM đã tải lại và kiểm tra ngày 15/12/2026

| Bản | Commit tạo image | Kích thước image | Gói GitHub Actions |
|---|---|---:|---|
| R0 UART | `765ad0f` | 5.794.989 byte | [R0 RAM ONLY](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49512336328/artifacts/16868732228) |
| Full RAM | `4c000e4` | 7.868.717 byte | [Full RAM ONLY](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49531372019/artifacts/16880075788) |

SHA-256 của image sau giải nén ZIP, theo thứ tự R0 và full RAM.

```text
05b617e6d446e1639b4d34cafcc59a3e0563ab2cf5831a700d3b861c93afd40b  openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.zImage
565321875491bc23fe319200a0f040b9c495dc075d88ae48299b991a90da6481  openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage
```

[Kiểm tra độc lập trên hai artifact](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49546432343) tại commit `7eadf3b` đạt cả hai job. CI đối chiếu SHA-256 đã ghim, giải nén kernel XZ và đọc CPIO. R0 có 732 mục, full có 1.186 mục. Cả hai có `/init`, `/sbin/init`, `/dev/console`, console đăng nhập và BusyBox ARM soft-float. Bản full chứa LuCI và module MT7603E, MT7615E. BusyBox lấy từ từng initramfs chạy dưới QEMU Cortex-A9. Bản full qua 61 ca kiểm tra MTD mô phỏng với `platform.sh` khớp từng byte. Chưa boot kernel trên SoC, chưa kiểm tra RF, web ZTE hay phục hồi trên máy thật.

[Run full ban đầu](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49513096638) biên dịch thành công nhưng dừng ở bước giải nén do thiếu quyền tạo thiết bị `/dev/console` trên runner. [Run sửa kiểm tra](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49530757521) chỉ giải nén các thư mục userspace cần thiết và đạt. [Bản full trong bảng](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49531372019) gồm cả thay đổi tiếp theo của parser NAND. Không áp dụng kết quả mô phỏng header cũ cho parser mới.

Để kiểm tra tĩnh sau khi giải nén một gói, chạy `python3 scripts/check-ramfs.py /path/to/image`. Tùy chọn `--qemu` chạy BusyBox và chỉ dùng với image được tin cậy, sau khi xác minh hash. Khi so sánh `platform.sh`, dùng mã nguồn trùng với bản build. Các gói GitHub Actions có thời hạn lưu, không phải bản phát hành.

## Các mốc phát triển trước đó

| Mốc | Commit | Run |
|---|---|---|
| R0 có lưu artifact | `765ad0f` | [R0](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49512336328) |
| DTB RAM chỉ đọc, kiểm tra QEMU và bảo vệ sysupgrade | `6380166` | [Full](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49513096638) lỗi giải nén trên runner |
| Kiểm tra độc lập và thu thông tin bo | `7405592` | [Regression](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49513790564) đạt 11 bài Python và 61 ca mô phỏng |

Mở run để xem trạng thái, log và artifact thực tế. Một lần biên dịch thành công chỉ xác nhận những bước có kết quả đạt trong lần chạy đó.

## Kết quả cục bộ

- Mẫu ZTE gốc khớp SHA-256 `7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b` và sáu CRC32 theo `scripts/check-stock.py`. CRC và hash mẫu không chứng minh stock chấp nhận chữ ký của image khác.
- DTC 1.7.2 biên dịch cả ba DTB từ cùng nguồn SoC. R0 có SHA-256 `58b643aac8d83f13c0f38253240b9ce03a968a410d096753a1d0ec6260fcc0ab`. Full RAM có SHA-256 `c53e779fb6960d45adbc7fb2cf3fec725ec146b357bda943ee74044193f5ef94`. DTB bản cài có SHA-256 `ad2b96932214e13c723446c0139a45c1c50d7500eee7ff173f2065bfbce3cea3`. Đây là hash DTB biên dịch độc lập.
- 11 bài kiểm tra Python đạt với DTB thật, header và tar tổng hợp, cùng cây sysfs/procfs mô phỏng. Các ca âm bao gồm CRC sai, DTB bị cắt, sai địa chỉ, trùng thành viên tar, phân vùng mất cờ chỉ đọc và hash thay đổi sau khi đóng gói. Dòng `FDT_ERR_NOTFOUND` trong bài xóa thuộc tính `read-only` là kết quả âm dự kiến.
- 52 ca sơ đồ MTD và 9 ca số thứ tự firmware đạt trong sh, bash và BusyBox ARM Debian 1.37.0 trên QEMU 10.0.13 CPU Cortex-A9. Không mở thiết bị MTD thật. CI full kiểm tra riêng BusyBox lấy từ SquashFS đã build và chạy script cấu hình cổng với các hàm UCI mô phỏng. Kiểm tra này không truyền gói tin qua PHY.
- Bản full RAM dùng DTB `fixed-partitions` với bảy phân vùng chỉ đọc. Không tạo đích `firmware`, `header` hay `rootfs_data`. Bản cài thử nghiệm vẫn dùng parser hai slot. Sysupgrade từ chối sơ đồ không khớp, slot dự phòng cho ghi, bad block đã báo, số thứ tự không rõ hoặc tràn và lỗi tạo file tạm. Lệnh `zte-return-to-stock` mặc định chỉ kiểm tra. Header đúng chưa đủ xác nhận nội dung slot dự phòng khởi động được.

Chạy lại bằng [workflow độc lập](../.github/workflows/board-tests.yml) hoặc từ thư mục repo với cây OpenWrt ghim trong script chuẩn bị và thư mục Linux 6.18 chứa `dt-bindings`.

```sh
bash scripts/check-boards.sh ../openwrt-h196a /path/to/linux/include
```

## Khi có bo thử

1. Xác minh tem đúng H196A V9, phiên bản phần mềm gốc, sơ đồ RAM, các vùng bootloader dùng, khả năng phục hồi và log UART từ lúc bật nguồn. Che thông tin riêng trước khi chia sẻ. Nếu chưa biết vùng nạp hoặc phương thức boot RAM an toàn, dừng tại đây.
2. Thử R0 trên RAM trước. Cần log boot tới shell, console hoạt động, hai CPU, bộ nhớ và không có phân vùng MTD. Thử tắt nguồn rồi khởi động lại vào stock. Ghi nhận kết quả cho đúng commit và SHA-256. Không dùng trang cập nhật web.
3. Chỉ sau khi R0 đạt, xác minh lại vùng nạp và giải nén cho full RAM lớn hơn. Tách bo khỏi mạng đang dùng. Kiểm tra `bootloader`, `tag`, `wifi`, `usercfg`, `defcfg`, `slot_a`, `slot_b` đều chỉ đọc. Dừng nếu xuất hiện vùng có quyền ghi, lỗi ECC hoặc cấu hình khác dự kiến.
4. Khi có shell trên RAM, có thể chuyển [ram-report.sh](../scripts/ram-report.sh) vào RAM rồi chạy `sh /tmp/ram-report.sh r0` hoặc `sh /tmp/ram-report.sh full` theo bản đang thử. Script đọc procfs/sysfs, không cấu hình thiết bị. Kiểm tra số lượng, tên và cờ phân vùng. Đối chiếu riêng kích thước, địa chỉ, ECC và bad block. Số radio hoặc trạng thái link không thay thế thử tải thực tế.
5. Đo từng cổng, DHCP, DNS, PPPoE, NAT, IPv6, LuCI và hai băng Wi-Fi trên mạng thử. Hoàn tất [các tiêu chí phần cứng](../goal.md) trước khi phát hành.

## Tái lập và đường cài web

[Run cũ của commit 8acd71a](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49445307563) ghi SHA-256 initramfs `ecfdafbbb3bdb820bfeb9c911a4efec38da3e036840e334fb3268726eb53c96d`, khác `54a8dfc8789a61bf8eb5237cf2d0abe3a7aaa77cddb9141d20d6d28bb1d86e8c` trong báo cáo cục bộ trước đây. Báo cáo mô tả làm sạch một số thành phần. Cần so sánh hai cây build độc lập trên cùng commit, cấu hình, feed và công cụ trước khi đánh dấu tái lập. Chưa xác định nguyên nhân sai khác.

Thử nghiệm QEMU trước đây chỉ chạy một số tiến trình và dùng NAND giả. Chưa xác minh toàn bộ HTTP, chính sách xác thực OEM, bootloader, ECC, nguồn điện hay phục hồi. Chưa có bằng chứng stock nhận file, khởi động lại và vào LuCI từ trình duyệt. Không phát hành file flash khi còn thiếu các mốc này.
