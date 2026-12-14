# H196A V9 R0 — bằng chứng từ mẫu V9.0.0C8_VN1

Ngày thử 14/12/2026. Đầu vào duy nhất từ thiết bị là gói cập nhật gốc. Các phép thử bên dưới chạy trên máy phát triển. Kết quả CI được ghi riêng ở [lần chạy R0 trên GitHub Actions](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49308279612).

## 1. Xác định đúng mẫu và kiểm tra lỗi dữ liệu

Chạy `python3 scripts/check-stock.py /path/to/stock.bin` với file cục bộ. Script chỉ đọc và yêu cầu đúng bản tham chiếu. Log từ mẫu đã phân tích:

```text
PASS ZTE @0x1b8 CRC32 9ee46206
PASS ZTE @0x310 CRC32 4870b341
PASS kernel CRC32 e817c3cd
PASS rootfs CRC32 53bd99de
PASS uImage header CRC32 b0583c25
PASS uImage payload CRC32 54485a5e
PASS reference SHA256 7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b
```

Mỗi lần thử dùng một bản sao trong RAM, đảo bit thấp nhất của đúng một byte rồi chạy lại hàm kiểm tra. Không gửi các bản sửa đổi tới modem.

| Offset bị thay đổi | Kết quả của script |
|---|---|
| `0x180` | Từ chối vì sai model |
| `0x124` | Từ chối vì sai phiên bản |
| `0x148` | CRC32 đầu tiên của header ZTE sai |
| `0x2F4` | CRC32 thứ hai của header ZTE sai |
| `0x334` | CRC32 kernel sai |
| `0x300314` | CRC32 vùng rootfs sai |
| `0x14` | Sáu CRC32 đều khớp nhưng SHA-256 sai |

Trường hợp cuối cho thấy sáu CRC không bao phủ toàn bộ file. Chưa xác minh cơ chế xác thực OEM. Việc suy ra rằng trang web sẽ chấp nhận image mới chỉ dựa vào CRC là thiếu căn cứ.

Hai nhóm số trong header tại `0x160` và `0x170` gợi ý hai vùng 25 MiB. Bốn giá trị ở `0x2F4` khớp hai cặp biên `[0x00700000, 0x02000000)` và `[0x02000000, 0x03900000)`. Đây là giả thuyết từ metadata gói và tài liệu [E2631](https://github.com/Zlion-Y/zte-e2631-openwrt/tree/a55e1136f8568e3d702b57fdca2b232dd00e7fe5/docs). Cần kiểm tra bằng sơ đồ MTD và log của chính H196A trước khi thiết kế cài đặt. R0 tắt bộ điều khiển flash.

## 2. Mô phỏng kernel stock

QEMU ARM 10.0.13 không liệt kê ZX279128S trong `-machine help`. Máy `virt` từ chối CPU Cortex-A9. Dùng Cortex-A15 với RAM 128 MiB để quan sát giai đoạn sớm. File thử là payload uImage gồm zImage nối DTB, dài 3.109.398 byte, SHA-256 `6ba8ea83f38e9af666bcb512d8782f8a91baf21aa5ff837d7fe046501f97d31a`.

Sau khi xác nhận SHA-256 file gốc, có thể tái hiện bằng GNU dd và QEMU:

```sh
dd if=stock.bin of=stock-zImage-dtb iflag=skip_bytes,count_bytes skip=884 count=3109398
timeout 6s qemu-system-arm -machine virt -cpu cortex-a15 -m 128M -smp 2 \
  -nodefaults -display none -monitor none -serial stdio -nic none -no-reboot \
  -kernel stock-zImage-dtb -d in_asm -D stock-exec.trace
```

Trích các khối lệnh QEMU dịch, theo thứ tự:

```text
0x40010000:  e1a00000  mov      r0, r0
0x40008000:  eb00224e  bl       #0x40010940
0xc001086c:  e5932014  ldr      r2, [r3, #0x14]
0xc0010870:  e3120020  tst      r2, #0x20
0xc0010874:  1afffffc  bne      #0xc001086c
```

Lệnh ở `0x40008000` khớp bốn byte đầu kernel đã giải nén. Hết 6 giây, lệnh timeout trả mã 124. Console chưa xuất log Linux. Trace cuối có vòng lặp kiểm tra một bit. Chưa xác định nguyên nhân dừng tiến triển. Phép thử chưa chạy được rootfs, trình cập nhật hay web ZTE. Mô hình này thiếu ngoại vi và bootloader thật của H196A.

## 3. Kiểm tra cấu hình R0

Checkout [OpenWrt Sanechips 6b062ab](https://github.com/ghahramani/openwrt/commit/6b062ab3c4248edbb04fabe73045b2429de2ed4b) với kernel 6.18.66. Chạy `bash scripts/prepare-r0.sh ../check-r0` thành công. Kconfig ghi nhận các giá trị sau:

```text
CONFIG_TARGET_BOARD="sanechips"
CONFIG_TARGET_SUBTARGET="generic"
CONFIG_TARGET_PROFILE="DEVICE_zte_zxhn-h196a-v9"
CONFIG_TARGET_ARCH_PACKAGES="arm_cortex-a9"
CONFIG_TARGET_ROOTFS_INITRAMFS=y
CONFIG_SOFT_FLOAT=y
```

DTC 1.7.2 biên dịch DTS R0 với SoC DTSI từ patch 026 của checkout trên, header clock/reset của target và header ARM GIC/IRQ Linux v6.18. Kết quả độc lập trước build đầy đủ:

```text
PASS R0 structure: 7805 bytes, DTB 7805 bytes at 0x0
SHA256 58b643aac8d83f13c0f38253240b9ce03a968a410d096753a1d0ec6260fcc0ab
```

Kiểm tra bằng `python3 scripts/check-r0.py --dtb-only board.dtb`. Script xác nhận model qua compatible, hai nhân Cortex-A9, RAM, đường console và trạng thái ngoại vi. Kiểm thử âm đã từ chối DTB có SPI bật và payload stock có compatible khác. Một fixture với header ARM tổng hợp và DTB R0 vượt qua kiểm tra cấu trúc ghép. Fixture chỉ dùng để kiểm tra parser.

Lần CI [đầu tiên](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49307927506) gặp lỗi checkout SHA-256. Sau khi khởi tạo Git đúng định dạng, runner đã qua checkout, cài công cụ và tạo cấu hình. Mốc build yêu cầu cả bước biên dịch và kiểm tra file đầu ra cùng đạt. Mốc cài qua web và thử tải trên bo vẫn đang bị chặn vì thiếu máy thử và môi trường cập nhật stock tương thích.
