# H196A V9 — Bằng chứng phân tích firmware gốc và giả lập QEMU-ARM

- **Ngày thực hiện:** 14/12/2026
- **Mẫu chuẩn:** `zxhnh196a_hv900_fv900c8_vn1_firmware.bin` (16.253.716 byte)
- **SHA-256 mẫu:** `7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b`
- **Tài liệu liên quan:** [goal.md](../goal.md), [Bao-cao-ZTE-H196A-V9-OpenWrt.md](Bao-cao-ZTE-H196A-V9-OpenWrt.md), [R0-evidence.md](R0-evidence.md)

Mọi giá trị dưới đây được trích trực tiếp từ tệp firmware gốc cục bộ và chạy trên **chính hai tệp thực thi ARM gốc `/bin/cspd` và `/bin/fw_flashing`** dưới `qemu-arm` với tệp NAND ảo 128 MiB. Không lưu tệp nhị phân độc quyền, khóa giải mã hay dữ liệu riêng tư vào kho mã nguồn.

## 1. Kết quả CI mốc R0

- [GitHub Actions run #49308279612](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49308279612): **ĐẠT (success)** toàn bộ các bước (`prepare-r0.sh`, biên dịch `sanechips/generic` OpenWrt 6.18.66 soft-float initramfs cho profile `zte_zxhn-h196a-v9`, kiểm tra header ARM zImage + DTB bằng `scripts/check-r0.py`, xác nhận không sinh ảnh flash ở R0).

## 2. Trích xuất phần cứng từ `vmlinux` gốc và rootfs đã giải mã

Chạy `python3 scripts/extract-stock-evidence.py /path/to/stock.bin --extract-dir /private/dir`:

- **`vmlinux.bin`** (giải nén từ `0x691C`): 6.073.664 byte, SHA-256 `903e01aedbf9b76fe6ebb042ebba9ea779ff3d506f5a7c553f39a7ab356c3a28`, có đủ bảng `kallsyms` (39.078 ký hiệu).
- **`stock.dtb`** (nối ở `zImage+0x2f5890`): 6.534 byte, SHA-256 `d5611520fc550d48bc578ab2b8d03aa5a4f5bc6e95d8c54db7da8c554a1f975a`.
- **Rootfs JFFS2 giải mã:** dùng khóa AES-128-ECB rút trực tiếp từ `vmlinux.bin` (`0xc04fdb58`, `decry_buf` @ `0xc01e5f88`), giải mã trọn vẹn 13.107.200 byte (`SHA-256: 07a3db9f29aeec71824c8323ad5a33089d801dba5a35bbf480166f6fea452553`), xác minh CRC 100% toàn bộ **1.315 dirent + 7.221 inode** (66 thư mục, 801 tệp, 122 symlink, 0 lỗi CRC).
- **`/etc/hardcode`:** `H196AV90_VN1`.
- **Giới hạn RAM đệm web `/var` (từ `/etc/rc`):** `mount -t tmpfs -o size=20480k tmpfs /var` (**20 MiB**). Vì vậy file factory nạp qua web **bắt buộc nhỏ hơn 20 MiB** (mục tiêu thực tế ≤ 14 MiB).

### 2.1. Bảng phân vùng MTD nội tại (`vmlinux @ 0xc042f150`)

| MTD | Tên | Offset | Kích thước | Vai trò |
|---|---|---:|---:|---|
| `mtd0` | `Whole flash` | `0x00000000` | `0x08000000` (128 MiB) | Toàn bộ SPI-NAND Winbond W25N01GV |
| `mtd1` | `Bootloader` | `0x00000000` | `0x00100000` (1 MiB) | Bootloader (`read-only`) |
| `mtd2` | `tag` | `0x00100000` | `0x00100000` (1 MiB) | Tham số nhà máy, MAC, khóa công khai RSA (`0x8001`) (`read-only`) |
| `mtd3` | `wifi` | `0x00200000` | `0x00100000` (1 MiB) | Phân vùng hiệu chuẩn Wi-Fi (`read-only`) |
| `mtd4` | `usercfg` | `0x00300000` | `0x00200000` (2 MiB) | Cấu hình người dùng stock (`read-only`) |
| `mtd5` | `defcfg` | `0x00500000` | `0x00200000` (2 MiB) | Cấu hình mặc định stock (`read-only`) |
| `mtd6` | `kernel1` | `0x00700000` | `0x01900000` (25 MiB) | **Slot A:** `[0x00700000, 0x02000000)` |
| `mtd7` | `kernel2` | `0x02000000` | `0x01900000` (25 MiB) | **Slot B:** `[0x02000000, 0x03900000)` |
| `mtd8` | `rootfs` | động | động | Khớp động theo bank đang chạy |

Vùng `[0x03900000, 0x08000000)` (71 MiB) không xuất hiện trong bảng MTD gốc và không được gắn trong `/etc/init.norm`.

### 2.2. Cổng Ethernet, LED, nút bấm và Wi-Fi (trích từ `vmlinux` + rootfs)

- **Ethernet (`zte_boardparam`):**
  - `h196q V9.0.0` (`@ 0xc05b0b20`, `board_id=1`, `ZX279128S`): 4 cổng nội bộ `idxs=[0, 1, 2, 3]`, `wan=0` (`zte_get_wan_port`).
  - `h196q V9.1.0` (`@ 0xc05b18d0`, `board_id=13`, `ZX279128S`): 3 cổng nội bộ `idxs=[0, 1, 3]`, `wan=0`.
  - Cả hai đều không dùng PHY ngoài (`gmac_port4` tắt); cổng 0 là `wan` (MDIO `10`), các cổng 1..3 là `lan1..lan3` (MDIO `11..13`).
- **LED (`pdt_led_config @ 0xc05d2314`, bank 16 GPIO/controller theo `gpio-zx279128s.c`, mức tích cực THẤP qua `0xc03da2ec=0` / `0xc03da2e4=1`):**
  - `red`: GPIO `40` (`&gpio2 8 GPIO_ACTIVE_LOW`)
  - `green`: GPIO `8` (`&gpio0 8 GPIO_ACTIVE_LOW`)
  - `blue`: GPIO `12` (`&gpio0 12 GPIO_ACTIVE_LOW`)
- **Nút bấm (`pdt_key_config @ 0xc05d1c04`, mức tích cực THẤP qua `0xc03da2d0`):**
  - `reset`: GPIO `6` (`&gpio0 6 GPIO_ACTIVE_LOW`)
  - `wps`: GPIO `10` (`&gpio0 10 GPIO_ACTIVE_LOW`)
- **Wi-Fi (xác nhận trực tiếp từ rootfs gốc):**
  - 2,4 GHz: `/etc/Wireless/MT7603e/MT7603E_EEPROM.bin` — 512 byte, `chip_id=7603`, SHA-256 `36a32835a6ea3f3314d6b5cc3ae67ffb1237493e12f5575001fa1bae5db1be26`.
  - 5 GHz: `/etc/Wireless/MT7613E/MT7613E_EEPROM.bin` — 1.536 byte, `chip_id=7663` (họ MT7613/MT7663), SHA-256 `77f328d892276a987ed6d3c8d1bdd72654ecf22bc3bda798fdbe0c1752bbb4e7`.

## 3. Phân tích ngược và giả lập QEMU-ARM đường nạp qua web gốc

Hai tệp thực thi trong rootfs gốc (`/bin/cspd` và `/bin/fw_flashing`) không bị strip ký hiệu. Phân tích mã máy ARM và chạy thực tế bằng `scripts/test-stock-emu.py` xác minh toàn bộ chuỗi kiểm tra:

1. **`VerifySign` (`cspd @ 0x10a840`):**
   - Đọc 16 byte magic `99999999 44444444 55555555 aaaaaaaa` và 4 byte `signlen` tại `0x10`.
   - **Tại `0x10aa30`: nếu `signlen == 0`**, ghi log `"signlen is 0, do not verfy sign!\n"` và **trả về `0` (ĐẠT)** mà không gọi `Sec_verify`.
   - Nếu `signlen != 0` (mẫu gốc có `signlen = 0x100`), đọc 256 byte chữ ký và gọi `GetTagParam(0x8001)` + `Sec_verify`.
2. **`UpgradeCheckFirmware` (`cspd @ 0x10ef68`) + `NandFlashHeader_Check` (`0x10b090`):**
   - Kiểm tra `crc1` tại `+0xA4` (CRC32 của `[0x00..0xA4)`), inner magic tại `+0xF4`, `crc2` tại `+0x1FC` (CRC32 của `[0x00..0x1FC)`), CRC32 vùng kernel (`+0x3C`) và CRC32 vùng rootfs (`+0x48`).
3. **`downUpgradeCheck` (`cspd @ 0x113adc`, `source/upgrade_vtel.c` — kiểm tra chống hạ cấp của Viettel):**
   - So sánh chuỗi phiên bản đang chạy (`V9.0.0C8_VN1`) với chuỗi phiên bản trong header (`+0x10`): yêu cầu độ dài lớn hơn hoặc (nếu bằng độ dài) lớn hơn theo thứ tự `strcmp`.
   - **Hệ quả bắt buộc:** ảnh factory **không được** giữ nguyên `V9.0.0C8_VN1`; phải đặt chuỗi phiên bản lớn hơn (ví dụ `V9.0.0C9_OWRT`).
4. **`UpgradeCheckUpgradeKey` (`cspd @ 0x10be88`):**
   - Đọc `curUpgradeKey1`/`curUpgradeKey2` từ `/proc/zte/verinfo/versionstates`; giữ nguyên cặp `0x266 / 0x1` (hoặc `key1 = 0`).
5. **`fw_flashing` (`SetVersionHeader` @ `0x9acc`, `WriteVersion` @ `0xa20c`):**
   - Ghi vào **bank không hoạt động** (`Bank A → Bank B [0x02000000, 0x03900000)`, `Bank B → Bank A [0x00700000, 0x02000000)`), đặt `slotStart`, `serial = maxversionum + 1`, `isNew = 1`, tính lại `crc2`, ghi header ngay sau thân ảnh tại `dst_start + bodySize`, rồi đọc lại kiểm chứng (`CheckFile` + `Checkheader`).

### Kết quả chạy thực tế trên `cspd` và `fw_flashing` gốc dưới `qemu-arm`

| Ca thử (trên ảnh không ký `signlen=0`, phiên bản `V9.0.0C9_OWRT`) | Kết quả thực tế từ binary gốc | Trạng thái |
|---|---|---|
| Ảnh hợp lệ (`V9.0.0C9_OWRT`, `key1=0x266`) | `VerifySign=0, NandFlashHeader_Check=0, downUpgradeCheck=0, UpgradeCheckFirmware=0` | **Đạt** |
| Mẫu hỏng: giữ nguyên phiên bản `V9.0.0C8_VN1` | `downUpgradeCheck=11, UpgradeCheckFirmware=8` (từ chối) | **Đạt** |
| Mẫu hỏng: sai `key1=0x1234` | `UpgradeCheckFirmware=10` (từ chối) | **Đạt** |
| Mẫu hỏng: đảo 1 bit ở `crc1` | `NandFlashHeader_Check=8, UpgradeCheckFirmware=8` (từ chối) | **Đạt** |
| Mẫu hỏng: đảo 1 bit ở `crc2` | `NandFlashHeader_Check=8, UpgradeCheckFirmware=8` (từ chối) | **Đạt** |
| Mẫu hỏng: đảo 1 bit ở kernel | `UpgradeCheckFirmware=8` (từ chối) | **Đạt** |
| Mẫu hỏng: đảo 1 bit ở rootfs | `UpgradeCheckFirmware=8` (từ chối) | **Đạt** |
| Mẫu hỏng: đảo 1 bit ở magic ngoài | `VerifySign=8, UpgradeCheckFirmware=8` (từ chối) | **Đạt** |
| `fw_flashing` chiều `Bank A → Bank B` (NAND ảo 128 MiB) | `CheckFile success! Check fw_header success!`, ghi đúng `[0x02000000..0x02f80200)`, `serial=6`, bảo toàn 100% `[0x0..0x2000000)` và `[0x3900000..0x8000000)` | **Đạt** |
| `fw_flashing` chiều `Bank B → Bank A` (NAND ảo 128 MiB) | `CheckFile success! Check fw_header success!`, ghi đúng `[0x00700000..0x01680200)`, `serial=7`, bảo toàn 100% `[0x0..0x700000)` và `[0x2000000..0x8000000)` | **Đạt** |

### Giới hạn của mô phỏng
- Môi trường `qemu-arm` thay thế `/dev/mtd0`, `/proc/zte/verinfo/versionstates`, `dbAPIGetView` và `reboot()` bằng shim (`scripts/emu/*.c`).
- Chưa giả lập U-Boot (`cspboot`, không nằm trong tệp cập nhật gốc), phần cứng PHY/Wi-Fi RF và quá trình nạp qua HTTP từ trình duyệt trên bo thật. Các hạng mục này phải tiếp tục xác minh trên bo H196A V9 thật theo [goal.md](../goal.md).
