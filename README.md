# OpenWrt cho ZTE ZXHN H196A V9

Dự án đang phát triển bản cài qua trang cập nhật của firmware gốc V9.0.0C8_VN1. Chưa có image được xác nhận dùng để cài trên thiết bị.

- [Mục tiêu và tiêu chí phát hành](goal.md)
- [Phân tích firmware gốc và khả năng port](docs/Bao-cao-ZTE-H196A-V9-OpenWrt.md)
- [Bằng chứng R0 và giới hạn mô phỏng](docs/R0-evidence.md)
- [Phân tích sâu vmlinux/rootfs gốc và giả lập QEMU-ARM (cspd + fw_flashing)](docs/Stock-forensics-and-QEMU-evidence.md)

## R0 — kiểm tra biên dịch

R0 dùng mã nguồn [Sanechips của PR #25469](https://github.com/openwrt/openwrt/pull/25469) tại commit ghi trong `scripts/prepare-r0.sh`. Profile tạo ARM zImage kèm initramfs và DTB, chỉ bật console UART. NAND, Ethernet, PCIe và Wi-Fi đang tắt. Địa chỉ nạp trên máy thật còn chờ xác minh. File R0 không dùng để nạp qua web.

Chạy từ thư mục repo trên Linux với các gói build trong [workflow](.github/workflows/r0.yml). Chọn một đường dẫn mới cho checkout OpenWrt.

```sh
bash scripts/prepare-r0.sh ../openwrt-r0
make -C ../openwrt-r0 -j8 download
make -C ../openwrt-r0 -j"$(nproc)"
python3 scripts/check-r0.py ../openwrt-r0/bin/targets/sanechips/generic/*-zte_zxhn-h196a-v9-initramfs.zImage
```

Kiểm tra cuối đọc header ARM và DTB nối ở cuối image. Kết quả đạt xác nhận cấu trúc file. Mốc boot phải có log từ bo thật. Workflow chỉ ghi kết quả vào log.
