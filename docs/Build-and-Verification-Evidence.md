# H196A V9 — Bằng chứng biên dịch và kiểm định T0–T4

- **Ngày thực hiện:** 14/12/2026
- **Firmware gốc đối chứng:** `zxhnh196a_hv900_fv900c8_vn1_firmware.bin` (`V9.0.0C8_VN1`, SHA-256 `7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b`)
- **Mã nguồn ghim cố định:**
  - OpenWrt Sanechips PR #25469 (`ghahramani/openwrt`): `6b062ab3c4248edbb04fabe73045b2429de2ed4b` (Linux `6.18.66`)
  - Feed `packages`: `38964b237e86f50b710b6784c883f0235d6435dd`
  - Feed `luci`: `87d7143d757972ffe29e266bb2f84a26cec22b51`
- **Gói chính trong ảnh:** `luci`, `kmod-mt7603`, `kmod-mt7615e`, `kmod-mt7663-firmware-ap`, `wpad-basic-mbedtls`, `mtd`, `nand-utils`, userspace ARM **soft-float** (`CONFIG_SOFT_FLOAT=y`).
- **Tài liệu liên quan:** [goal.md](../goal.md), [Stock-forensics-and-QEMU-evidence.md](Stock-forensics-and-QEMU-evidence.md)

## 1. Ảnh đầu ra và kiểm tra tái lập

Bản build cục bộ (có tùy chọn nạp kèm 2 file EEPROM nền tách offline từ firmware gốc của chủ máy, không commit vào Git) sinh ra 3 tệp tại `bin/targets/sanechips/generic/`:

| Tệp | Kích thước | SHA-256 | Vai trò |
|---|---:|---|---|
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin` | 9.044.500 B (**8,63 MiB**) | `1ea2d08e7bb86d52b7713e2b2583a141fba3fee589f477b6310c2fabf14961e4` | Ảnh nạp qua trang web firmware ZTE gốc `V9.0.0C8_VN1` (`< 20 MiB` giới hạn `/var` tmpfs) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin` | 8.243.469 B (**7,86 MiB**) | `b0eec570c1e5bb5984beecfc37d401a13e34d12f053f199ec6a5e55706264ff8` | Ảnh nâng cấp nội bộ trong OpenWrt (giữ nguyên `peer_slot` chứa stock) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` | 7.867.663 B (**7,50 MiB**) | `d80ecd3595098f79a1cc27659a2e67b73f265c81cc5dc30315a9afa396a23df5` | Ảnh chạy thử trên RAM qua U-Boot TFTP (`load=entry=0x44008000`, nằm trong 128 MiB) |

- **Kiểm tra biên dịch tái lập (lần 2 sạch `target/linux/clean` + `package/base-files/clean`):** **ĐẠT — TRÙNG KHỚP BIT-FOR-BIT 100% (0 byte sai khác)** trên toàn bộ 8 tệp trong `sha256sums` (`factory.bin`, `sysupgrade.bin`, `initramfs.uImage`, `manifest`, `profiles.json`, `config.buildinfo`, `feeds.buildinfo`, `version.buildinfo`). Danh sách gói lưu tại [h196a-v9.manifest](h196a-v9.manifest).

## 2. Thiết kế lưu trữ dual-slot an toàn (`zte_dualslot.c`)

Để ảnh factory hoạt động nhất quán bất kể `fw_flashing` gốc nạp vào **Slot A** (`0x00700000`) hay **Slot B** (`0x02000000`), nhân Linux 6.18 tích hợp parser MTD [zte_dualslot.c](../target/files/drivers/mtd/parsers/zte_dualslot.c) (`CONFIG_MTD_ZTE_DUALSLOT_PARTS=y`):

- **Giữ nguyên chỉ đọc (`read-only`)** 5 phân vùng gốc khớp bảng MTD `vmlinux @ 0xc042f150`: `bootloader`, `tag` (gắn `nvmem-layout` `macaddr@1e`), `wifi`, `usercfg`, `defcfg`, cùng toàn bộ `peer_slot` (chứa firmware stock nguyên vẹn) và `unused_upper` (71 MiB vùng trên).
- Quét hai slot 25 MiB theo đúng quy tắc `cspboot` (inner magic `+0xF4`, `crc1` `+0xA4`, chọn `serial` lớn nhất có SquashFS `hsqs` tại `slot + ALIGN(kSize, 128KiB)`).
- Trong slot OpenWrt đang chạy:
  - `kernel`: `slot + 0x000000` (4 MiB, `RO`)
  - `rootfs`: `slot + 0x400000` (4,63 MiB SquashFS khớp `rSize` mà `cspboot` kiểm CRC, `RO`)
  - `header`: `slot + 0x8a0000` (128 KiB chứa header ZTE 512 byte, `RW`)
  - `rootfs_data`: `slot + 0x8c0000` (**16,25 MiB** trống hoàn toàn **sau** header — ghi overlay không bao giờ làm hỏng vùng CRC `rSize` của `cspboot`, không đụng header và không đụng `peer_slot` stock).
- **Quay lại firmware gốc:** chạy `zte-return-to-stock` (xác minh `peer_slot` còn header ZTE hợp lệ trước khi xóa 128 KiB `header` của slot OpenWrt rồi reboot về stock `V9.0.0C8_VN1`).

## 3. Kết quả kiểm định tự động T0–T4 trên chính tệp đầu ra

Lệnh chạy: `python3 scripts/verify-h196a-release.py --stock-bin ... --stock-extract ... --factory ... --sysupgrade ... --initramfs ...`

| Mức | Nội dung kiểm định | Mẫu âm bản | Kết quả |
|---|---|---|---|
| **T0** | SHA-256 + 6 CRC32 firmware gốc; trích trực tiếp bảng LED/nút/WAN/MTD từ `vmlinux` gốc lúc chạy | Đảo 1 bit từng vùng (`check-stock.py`) | **Đạt** |
| **T1** | Mở DTB gắn cuối zImage bên trong `factory.bin` (`10.263 B`), đối chiếu `memory@40000000=128MiB`, LED (`red=gpio2:8`, `green=gpio0:8`, `blue=gpio0:12` active-low), nút (`reset=gpio0:6`, `wps=gpio0:10` active-low), Ethernet (`port0=wan`, `port1..3=lan1..3`, `port4=disabled`), `pcie0/1=okay`, 5 phân vùng MTD gốc `read-only`, `zte,slot-a/b` | Đưa `stock.dtb` vào → bị từ chối | **Đạt** |
| **T2** | Kiểm tra `factory.bin` (`8,63 MiB < 20 MiB`), `signlen=0`, uImage `0x40008000`, `hsqs`, quy tắc căn `cspboot`; `sysupgrade.bin` tar; `initramfs.uImage` `load=entry=0x44008000` | Kiểm tra CRC & giới hạn kích thước | **Đạt** |
| **T3** | Chạy **chính `/bin/cspd` gốc** và **chính `/bin/fw_flashing` gốc** dưới `qemu-arm` trên tệp `factory.bin` thật: `cspd` trả về `0/0/0/0`; `fw_flashing` nạp cả 2 chiều `Bank A→B` (`0x2000000`, header `0x28a0000`) và `Bank B→A` (`0x700000`, header `0xfa0000`) với `CheckFile success! Check fw_header success!`, bảo toàn 100% vùng ngoài bank đích; kiểm tra thuật toán `zte_dualslot` tách đúng `rootfs_data = 16,25 MiB` và giữ nguyên stock ở `peer_slot` | 7 mẫu hỏng: giữ nguyên `V9.0.0C8_VN1` (`rc=11`), sai `key1` (`rc=10`), đảo 1 bit `crc1`/`crc2`/kernel/rootfs/magic (`rc=8`) → **7/7 bị chặn** | **Đạt** |
| **T4** | Giải nén SquashFS trực tiếp từ `factory.bin`, kiểm tra đủ `luci`, `uhttpd`, `dropbear`, `mt7603e.ko`, `mt7615e.ko`, `mt7603_e1/e2.bin`, `mt7663_n9/pr2h_rebb.bin`, script mạng/LED/calibration/`sysupgrade`/`zte-return-to-stock`, kiểm tra cú pháp `sh -n`, xác nhận ELF **soft-float ABI** và chạy thực thi `busybox` OpenWrt dưới `qemu-arm` | Thiếu tệp bắt buộc hoặc sai ABI sẽ dừng `FAIL` | **Đạt** |

## 4. Trạng thái đối chiếu theo `goal.md` (trung thực trước khi phát hành)

| Tiêu chí trong `goal.md` | Trạng thái hiện tại | Ghi chú |
|---|---|---|
| Build tái lập | **Đạt** | Đã ghim OpenWrt + feeds `packages`/`luci`; build sạch 2 lần trùng khớp SHA-256 bit-for-bit 100%, đã lưu [h196a-v9.manifest](h196a-v9.manifest) |
| Kiểm định tĩnh & giả lập web gốc (T0–T4) | **Đạt** | Đã chứng minh trên chính `/bin/cspd` & `/bin/fw_flashing` gốc dưới `qemu-arm` |
| Khởi động thử trên bo thật (`initramfs` / UART) | **Chưa chạy** | Cần bo H196A V9 thật |
| Lưu trữ & phục hồi trên bo thật | **Chưa chạy** | Cần sao lưu NAND và thử `zte-return-to-stock` trên bo thật |
| Cài từ trang web ZTE trên bo thật | **Chưa chạy** | Cần nạp `factory.bin` qua trình duyệt trên bo chạy `V9.0.0C8_VN1` thật |
| Mạng, LuCI, SSH, LED, nút bấm trên bo thật | **Chưa chạy** | Cần đo thông lượng & kiểm tra từng jack vật lý trên bo thật |
| Wi-Fi 2,4 GHz (MT7603E) & 5 GHz (MT7613E/MT7663) trên bo thật | **Chưa chạy** | Lưu ý trên H199A cùng SoC, 5 GHz MT7613/MT7663 từng có vấn đề ổn định link PCIe — cần stress test kỹ trên H196A V9 thật |
| Độ ổn định 24h + 10 cold boot + 10 reboot + vòng lặp `sysupgrade` | **Chưa chạy** | Bắt buộc đạt trước khi công bố ở mục GitHub Releases |

**Không xuất bản GitHub Release** cho đến khi các mục trên bo thật đạt đủ bằng chứng theo [goal.md](../goal.md).
