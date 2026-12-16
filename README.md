# OpenWrt cho ZTE ZXHN H196A V9

**Đang thử nghiệm. Chưa có file được xác nhận cài qua web ZTE V9.0.0C8_VN1.** Chỉ kiểm tra trên bo thử đúng phiên bản. Giữ nguyên firmware gốc trên máy đang sử dụng.

[Kết quả giả lập H196A V9](docs/VM-lab-2026-12-16.md) · [Mã chạy thử](vm/README.md)

Đã ghi trên năm bản sao NAND ảo và khởi động OpenWrt thành công 10/10 lượt. Máy ảo nạp trực tiếp kernel đọc lại từ NAND. Chưa kiểm tra trình cập nhật ZTE hoặc bootloader. Gói CI `QEMU-ONLY` lưu một ngày, chỉ chứa hai đĩa thử nghiệm. Không dùng chúng trên thiết bị thật.

| Bản | Chức năng | Giới hạn |
|---|---|---|
| [R0](https://github.com/gianguyen14/h196a-openwrt/actions/workflows/r0.yml) | ARM zImage, initramfs, UART. Tắt NAND, Ethernet và PCIe | Thử RAM đầu tiên. Chưa xác nhận địa chỉ nạp trên máy thật |
| [Full RAM](https://github.com/gianguyen14/h196a-openwrt/actions/workflows/build-h196a.yml) | uImage, LuCI, mạng dây, driver Wi-Fi 2,4/5 GHz và DTB riêng với bảy phân vùng chỉ đọc | Chỉ thử sau R0. Cần đo trên bo thật để xác nhận lưu trữ, mạng và RF |
| Factory và sysupgrade | Đầu ra phòng thử nghiệm của bản full | Không đưa vào artifact tải xuống. Chưa kiểm chứng cài đặt, nâng cấp hay phục hồi |

[Hai bản RAM đã kiểm tra, đường tải và SHA-256](docs/RAM-validation.md) · [Kết quả chạy lại BusyBox từ cả hai artifact](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49546432343)

## Kiểm tra bản thử

Chọn run thành công trong bảng trên. Tải gói có tên chứa `RAM-ONLY` tại mục **Artifacts**, giải nén rồi chạy trong thư mục vừa giải nén trên Linux.

```sh
sha256sum --strict -c SHA256SUMS
cat README.txt ram-check.log
```

Đối chiếu commit trong `README.txt` và hash của image với log của chính run đó. Mỗi gói chứa một image RAM. `build-hashes.txt` còn có thể liệt kê hash của các file chỉ tồn tại trên runner. CI tải lại gói và so sánh với bản gốc. Thời hạn lưu yêu cầu là 30 ngày. Run cũ chỉ có log sẽ không có gói để tải.

**Không tải zImage hoặc uImage lên trang cập nhật firmware.** Chỉ có file gốc thì chưa thể xác thực vùng RAM trống, danh sách lệnh bootloader, trạng thái NAND hay đường phục hồi. [Hướng dẫn ghi nhận kết quả thử RAM](docs/RAM-validation.md) nêu các điểm cần kiểm tra trước khi làm việc với bo.

## Build trên Linux

Dùng các phụ thuộc ghi trong workflow tương ứng và một thư mục mới cho mỗi lần chuẩn bị. Các lệnh build không cần file firmware ZTE.

```sh
bash scripts/prepare-r0.sh ../openwrt-r0
make -C ../openwrt-r0 -j8 download
make -C ../openwrt-r0 -j"$(nproc)"
python3 scripts/check-r0.py ../openwrt-r0/bin/targets/sanechips/generic/*-zte_zxhn-h196a-v9-initramfs.zImage
```

```sh
bash scripts/prepare-h196a.sh ../openwrt-h196a
make -C ../openwrt-h196a -j8 download
make -C ../openwrt-h196a -j"$(nproc)"
python3 scripts/check-full.py ../openwrt-h196a/bin/targets/sanechips/generic
```

## Bằng chứng

- [HW NAT, driver PPE và phép thử fw4 trên máy ảo](docs/HW-NAT.md)

- [Thử nghiệm trước với máy virt, dừng trước upload](docs/VM-web-2026-12-16.md)
- [Mục tiêu và tiêu chí phát hành](goal.md)
- [Kiểm tra RAM, thay đổi CI và giới hạn](docs/RAM-validation.md)
- [Kiểm thử độc lập với dữ liệu mô phỏng](https://github.com/gianguyen14/h196a-openwrt/actions/workflows/board-tests.yml)
- [Firmware gốc và khả năng port](docs/Bao-cao-ZTE-H196A-V9-OpenWrt.md)
- [Đối chiếu 5 bản NAND C3, C5, C6, C10, C18](docs/NAND-dumps.md)
- [R0 và giới hạn mô phỏng](docs/R0-evidence.md)
- [Kiểm tra thành phần firmware gốc bằng QEMU-ARM](docs/Stock-forensics-and-QEMU-evidence.md)
- [Ghi nhận T0–T5 của bản trước](docs/Build-and-Verification-Evidence.md)
