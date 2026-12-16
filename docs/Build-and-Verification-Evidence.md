# H196A V9 — Bằng chứng biên dịch, rà soát sâu và kiểm định T0–T5

> Tài liệu lịch sử trước khi tách DTB RAM. Xem [giới hạn, sai khác SHA-256 và kiểm tra mới](RAM-validation.md). Chưa xác nhận cài web trên máy thật.

- **Ngày cập nhật:** 16/12/2026
- **Firmware gốc đối chứng:** `zxhnh196a_hv900_fv900c8_vn1_firmware.bin` (`V9.0.0C8_VN1`, SHA-256 `7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b`)
- **Mã nguồn ghim cố định:**
  - OpenWrt Sanechips PR #25469 (`ghahramani/openwrt`): `6b062ab3c4248edbb04fabe73045b2429de2ed4b` (Linux `6.18.66`)
  - Feed `packages`: `38964b237e86f50b710b6784c883f0235d6435dd`
  - Feed `luci`: `87d7143d757972ffe29e266bb2f84a26cec22b51`
- **Gói chính trong ảnh:** `luci`, `kmod-mt7603`, `kmod-mt7615e`, `kmod-mt7663-firmware-ap`, `wpad-basic-mbedtls`, `mtd`, `nand-utils`, userspace ARM **soft-float** (`CONFIG_SOFT_FLOAT=y`).
- **Tài liệu liên quan:** [goal.md](../goal.md), [Stock-forensics-and-QEMU-evidence.md](Stock-forensics-and-QEMU-evidence.md)

## 1. Ảnh đầu ra và kiểm tra tái lập (100% mã nguồn mở, không cần blob vendor offline)

Bản build thuần mã nguồn mở sinh ra 3 tệp tại `bin/targets/sanechips/generic/`:

| Tệp | Kích thước | SHA-256 | Vai trò |
|---|---:|---|---|
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin` | 9.044.500 B (**8,63 MiB**) | `54c89f9b72e6dabe33d2cda338298c2681d49d702a6eb04d03e05f1f5f85ce2f` | Ảnh thử nghiệm dành cho mục tiêu cài qua web firmware ZTE gốc `V9.0.0C3..C13_VN1` / `P3_ZT196` (`< 18 MiB`, an toàn với giới hạn `/var` tmpfs 20 MiB) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin` | 8.274.189 B (**7,89 MiB**) | `736cf53076f49f273691197e06ff57d4d6ea1a11a6b6eb2643f3ead22c118b01` | Ảnh nâng cấp nội bộ trong OpenWrt (giữ nguyên `peer_slot` chứa stock, hỗ trợ `UPGRADE_BACKUP`, có read-back verify + tự retry) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` | 7.897.125 B (**7,53 MiB**) | `eae03bcbb2ca63609b391336d51291902580eb604852ee371ca3248309c1be11` | Ảnh chạy thử trên RAM qua U-Boot TFTP (`load=entry=0x44008000`, nằm trong 128 MiB) |

- **Kiểm tra biên dịch tái lập xuyên môi trường (P3 — Đạt 3/3 bit-for-bit):** Đã khắc phục triệt để các nguồn sai khác giữa các cây build độc lập (`CONFIG_BUILDBOT=y` tránh chép khóa ECDSA tạm `public-key.pem`, tắt `SIGNED_PACKAGES`/`SIGN_EACH_PACKAGE`/`SIGN_FIRMWARE`, bật `CONFIG_REPRODUCIBLE_DEBUG_INFO=y` dùng `-ffile-prefix-map`, ghim `CONFIG_KERNEL_BUILD_USER="builder"`, `CONFIG_KERNEL_BUILD_DOMAIN="buildhost"`, ghim `version.date` = `1797101579`, đồng bộ mtime overlay trong `scripts/prepare-h196a.sh`). Đã build 2 cây hoàn toàn độc lập với đường dẫn/độ dài path, user/host và timezone khác nhau (`<build>/repro-A` với `KBUILD_BUILD_USER=alice KBUILD_BUILD_HOST=hostA TZ=UTC` so với `<build>/repro-B-longer-path` với `KBUILD_BUILD_USER=bob KBUILD_BUILD_HOST=hostB TZ=Asia/Ho_Chi_Minh`): **cả 3 tệp (`factory.bin`, `sysupgrade.bin`, `initramfs.uImage`) trùng khớp tuyệt đối từng byte (`cmp -s` = 0, lệch 0 byte, cùng SHA-256)**. Danh sách gói lưu tại [h196a-v9.manifest](h196a-v9.manifest).

## 2. Kết quả rà soát sâu toàn hệ thống & 5 lỗi nghiêm trọng đã phát hiện và vá triệt để

Qua dịch ngược sâu `/bin/httpd`, `/bin/cspd`, `/bin/fw_flashing`, `/bin/wificali`, `/lib/libcommfun.so`, `/lib/libtagparam.so`, `/lib/modules/mt7603eap.ko`, `/lib/modules/mt7663_ap.ko`, bảng `zte_boardparam`/`synopsys_pcie` trong `vmlinux.bin`, cùng đối chiếu trực tiếp mã nguồn Linux 6.18.66 (`mtdpart.c`, `mtdsplit_squashfs.c`, `pcie-zx279128s.c`, `zx279128s-main.c`), `fstools`, `mtd` và `mt76`:

1. **Vá lỗi deadlock L2C-310 trên Wi-Fi 2,4 GHz (`mt7603/mac.c`):**
   - Bản vá `001-wifi-mt76-serialize-register-reads-with-outer-cache.patch` của PR #25469 bỏ sót hai lệnh `readl(&q->regs->dma_idx)` và `readl(&q->regs->cpu_idx)` trong `mt7603_tx_hang()` (vì H3600 chỉ dùng `mt7915`). Trên ZX279128S dùng L2C-310 (`CONFIG_CACHE_L2X0_IO_LOCK=y`), mọi lệnh đọc PCIe không đi qua `outer_io_lock()` sẽ gây treo cứng CPU khi tranh chấp cache sync giữa 2 nhân.
   - **Đã vá:** [900-mt76-h196a-l2c-lock-and-wifi-caldata.patch](../target/patches-mt76/900-mt76-h196a-l2c-lock-and-wifi-caldata.patch) chuyển cả 2 lệnh đọc sang `mt76_readl()` (`outer_io_lock()`/`outer_io_unlock()`).

2. **Vá lỗi tải factory calibration Wi-Fi (bỏ script chết `11-mt76-caldata`, nạp trực tiếp từ RAW MTD `wifi`):**
   - `mt7603e` và `mt7615e`/`mt7663` **không gọi** `request_firmware("mediatek/mt7603_eeprom.bin")` hay `mt7663_eeprom.bin` nên script hotplug cũ là dead code; đồng thời dịch ngược `/bin/wificali` (`getwificalidata_fromflash @ 0x8e68`) và `mt7603eap.ko` (`RtmpChipOpsEepromHook` + `RtmpFlashRead`) chứng minh phân vùng `wifi` (`/dev/mtd2`) là **RAW SPI-NAND** (không phải JFFS2) với bố cục cố định:
     - **2,4 GHz `MT7603E`:** offset `0x00000`, dài `0x200` (512 B), magic `0x7603` LE.
     - **5 GHz `MT7613E/MT7663`:** offset `0x20000` (128 KiB), dài `0x600` (1536 B), magic `0x7663` LE.
   - **Đã vá:** Bổ sung hàm `mt76_get_mtd_eeprom_by_magic()` trong [900-mt76-h196a-l2c-lock-and-wifi-caldata.patch](../target/patches-mt76/900-mt76-h196a-l2c-lock-and-wifi-caldata.patch) tự đọc đúng calibration thật của từng router từ RAW MTD `wifi` theo chip magic (`0x7603`/`0x7663`, kiểm tra bad block, hoạt động bất kể thứ tự `pcie0`/`pcie1`, fallback eFuse nếu flash trống) và gỡ bỏ script `11-mt76-caldata`.

3. **Vá 3 lỗi chí mạng trong `sysupgrade` (`target/base-files/lib/upgrade/platform.sh`):**
   - `/lib/upgrade/stage2` không tự sao chép `head`, `tr`, `nanddump` vào ramfs → trước đây mọi phép tính CRC32 (`gzip|tail|head`) và padding `0xFF` (`tr`) sẽ hỏng khi chạy thật trong ramfs.
   - Trước đây `platform.sh` gọi `mtd erase rootfs_data` **sau** khi ghi slot mới → nếu `rootfs` mới lớn hơn bản cũ >= 128 KiB, phân vùng `rootfs_data` cũ của nhân đang chạy sẽ đè lên và **xóa hỏng ngay `rootfs`/`header` vừa ghi**.
   - Trước đây `UPGRADE_BACKUP` (`/tmp/sysupgrade.tgz`) chỉ `echo` thông báo và bị mất khi reboot (không giữ được cấu hình).
   - **Đã vá:** Khai báo `RAMFS_COPY_BIN="/usr/bin/head /usr/bin/tr /usr/sbin/nanddump"`; đệm header đủ 128 KiB; xóa chính xác vùng `[new_data_off, 25 MiB)` trên `/dev/mtd${fw_idx}` bằng `flash_erase` (tuyệt đối không đụng phân vùng `rootfs_data` cũ); dùng `mtd -s "$new_data_off" -j "$UPGRADE_BACKUP" write` với `JFFS2_EOF` tại đúng `new_data_off` để bảo toàn cấu hình chuẩn OpenWrt; và tự kiểm CRC1+CRC2 trước khi ghi flash.

4. **Gia cố parser dual-slot (`target/files/drivers/mtd/parsers/zte_dualslot.c`):**
   - Bổ sung kiểm tra đầy đủ cả **`crc1` (`+0xA4`) và `crc2` (`+0x1FC`)** khớp tuyệt đối `cspboot` (ngăn header ghi dở có `serial=0xffffffff` thắng slot hợp lệ).
   - Bổ sung bước nhảy qua bad block SPI-NAND (`zte_advance_good_blocks`) khi tính địa chỉ `rootfs` sau `ALIGN(ksize, 128KiB)` byte logic.
   - Khóa kích thước `rootfs` bằng đúng `ALIGN(rsize, 128KiB)` để `mtdsplit_squashfs` luôn tính `size == 0` và không bao giờ tách nhầm một `rootfs_data` thứ hai bên trong vùng CRC của `cspboot`.

5. **Gia cố `zte-return-to-stock` (`target/base-files/usr/sbin/zte-return-to-stock`):**
   - Đọc header `peer_slot` qua `nanddump --bb=skipbad` và xác minh đầy đủ **inner magic + `crc1` + `crc2`** (kèm in chuỗi phiên bản + `serial` stock) trước khi cho phép xóa `header` OpenWrt.

6. **Cứng hóa hiệu năng & an toàn nạp web không-serial (đợt hardening):**
   - **Hiệu năng mặc định (`99-h196a-tuning`):** bật `firewall.@defaults[0].flow_offloading='1'` (software offload) và `network.globals.packet_steering='1'` (trải softirq mạng 2 nhân Cortex-A9) ở lần boot đầu; giữ `flow_offloading_hw='0'` mặc định (PPE IPv4 `zx279128s-ppe.c` + `kmod-nft-offload` đã biên dịch sẵn, bật tay qua LuCI sau khi ổn định).
   - **Read-back verify cho `sysupgrade` (`platform.sh`):** sau khi `mtd write`, đọc ngược streaming kernel (`-s 0`), rootfs (`-s "$kpad_size"`) và header 512 B (`-s "$body_size"`) từ `/dev/mtd${fw_idx}` (`--bb=skipbad`) so khớp CRC32; lệch lần 1 tự thử ghi lại 1 lần từ RAM; lệch cả lần 2 chủ động xóa block header mới (`flash_erase -q "$fw_dev" "$body_size" 1`) để `cspboot` fallback sạch về stock.
   - **Trial-boot auto-revert 15 phút (`h196a-trial`, `h196a-trial-daemon`, `h196a-trial-keep`, hook nút WPS `10-h196a-trial`, `keep.d/h196a-trial`):** chỉ kích hoạt khi có `/etc/h196a-trial-armed`, chưa có `/etc/h196a-trial-committed`, và `/proc/mtd` có cả `header` + `peer_slot` (an toàn cho RAM-only `initramfs`); nhấp chậm LED đỏ `red:status`, chờ 15 phút; xác nhận qua `h196a-trial-keep` (đợi `/overlay` JFFS2) hoặc nhấn nút **WPS**; quá hạn tự gọi `zte-return-to-stock --confirm-erase`.
   - **Kiểm định bổ sung:** `test-upgrade-guards.sh` PASS **52 layout + 9 serial + 5 read-back + 4 trial-boot** trên `sh`, `bash` và chính **BusyBox ARM OpenWrt** (`qemu-arm`).

## 3. Các thành phần đã đối chiếu tĩnh trong bản trước

- **Chuỗi web upgrade gốc (`httpd` → `cspd` → `fw_flashing`):** Đã kiểm tra toàn bộ callback đăng ký qua `upgradeEventListRegister`, `SetEnvPara` (chỉ ghi `UP_RESULT=FAIL:13` khi lỗi), `check_ver_board` (không gọi trong `main`, và `BitVidMap` đặt `0xFF`), `WriteVersion` (xóa sạch toàn bộ bank đích 25 MiB nên `rootfs_data` luôn sạch `0xFF` cho JFFS2 lần boot đầu), và `CspSwitchVersion` (xác nhận `cspboot` chỉ chọn slot qua header `serial`/`isNew`/`CRC`).
- **Cơ chế đồng bộ dual-boot `/bin/syn_version` (cảnh báo khi quay về stock):** `/bin/syn_version` là daemon riêng của **firmware ZTE gốc** (`copy_version` chép slot hiện tại sang slot đối diện). **Khi đang chạy OpenWrt thì KHÔNG có `syn_version` nên KHÔNG xảy ra resync** — `peer_slot` chứa stock gốc luôn được giữ nguyên vẹn và an toàn cho `zte-return-to-stock`. Rủi ro chỉ xuất hiện **sau khi đã quay về firmware ZTE gốc**: nếu để router chạy stock quá ~5 phút, `syn_version` của stock sẽ tự chép stock đè lên slot OpenWrt (muốn quay lại OpenWrt khi đó phải nạp lại `factory.bin`).
- **Handoff boot & dòng lệnh nhân:** `CONFIG_ARM_APPENDED_DTB=y`, `CONFIG_ARM_ATAG_DTB_COMPAT=y`, `CONFIG_CMDLINE_FORCE=y` (`console=ttyAMA0,115200n8`), `CONFIG_MTD_ROOTFS_ROOT_DEV=y`, `CONFIG_JFFS2_FS=y` + `CONFIG_JFFS2_FS_WRITEBUFFER=y`, `uImage` `load=entry=0x40008000` khớp 100% `uImage` gốc.
- **Định dạng `tag` & MAC:** Dịch ngược `_findParam` trong `libcommfun.so` xác nhận bản ghi TagParam đầu tiên (`0x0100`, 12 B header + 16 B record header + 2 B key = `0x1e`) đặt đúng Base MAC 6 byte tại `tag + 0x1e`; `nvmem-layout` gắn qua `parts[idx].of_node`; `mac80211` có patch `120-cfg80211_allow_perm_addr_change.patch` cho phép `05-fix-wifi-mac` ghi `/sys${DEVPATH}/macaddress`.
- **Ethernet (`zx279128s-main.c`) & PCIe (`pcie-zx279128s.c`):** `port0=wan`, `port1..3=lan1..3`, `port4=disabled` sạch; `pcie-zx279128s.c` xử lý chia sẻ GPIO `-EBUSY` và thả `GPIO 53`/`GPIO 55` ở mức HIGH giống `zte_boardparam` mặc định; `pinmux+0x0c` bit 14 (`pcie0`) và bit 1 (`pcie1`) khớp chính xác `synopsys_pcie_controller_setting`.

## 4. Kết quả kiểm định tự động T0–T5 trên chính tệp đầu ra

Lệnh chạy: `python3 scripts/verify-h196a-release.py --stock-bin ... --stock-extract ... --factory ... --sysupgrade ... --initramfs ...`

| Mức | Nội dung kiểm định | Mẫu âm bản | Kết quả |
|---|---|---|---|
| **T0** | SHA-256 + 6 CRC32 firmware gốc; trích trực tiếp bảng LED/nút/WAN/MTD từ `vmlinux` gốc lúc chạy | Đảo 1 bit từng vùng (`check-stock.py`) | **Đạt** |
| **T1** | Mở DTB gắn cuối zImage bên trong `factory.bin` (`10.263 B`), đối chiếu `memory@40000000=128MiB`, LED (`red=gpio2:8`, `green=gpio0:8`, `blue=gpio0:12` active-low), nút (`reset=gpio0:6`, `wps=gpio0:10` active-low), Ethernet (`port0=wan`, `port1..3=lan1..3`, `port4=disabled`), `pcie0/1=okay`, 5 phân vùng MTD gốc `read-only`, `zte,slot-a/b` | Đưa `stock.dtb` vào → bị từ chối | **Đạt** |
| **T2** | Kiểm tra `factory.bin` (`8,63 MiB < 20 MiB`), `signlen=0`, uImage `0x40008000`, `hsqs`, quy tắc căn `cspboot`; `sysupgrade.bin` tar; `initramfs.uImage` `load=entry=0x44008000` | Kiểm tra CRC & giới hạn kích thước | **Đạt** |
| **T3** | Chạy **chính `/bin/cspd` gốc** và **chính `/bin/fw_flashing` gốc** dưới `qemu-arm` trên tệp `factory.bin` thật: `cspd` trả về `0/0/0/0`; `fw_flashing` nạp cả 2 chiều `Bank A→B` (`0x2000000`, header `0x28a0000`, `serial=6`) và `Bank B→A` (`0x700000`, header `0xfa0000`, `serial=7`) với `CheckFile success! Check fw_header success!`, bảo toàn 100% vùng ngoài bank đích | 7 mẫu hỏng: giữ nguyên `V9.0.0C8_VN1` (`rc=11`), sai `key1` (`rc=10`), đảo 1 bit `crc1`/`crc2`/kernel/rootfs/magic (`rc=8`) → **7/7 bị chặn** | **Đạt** |
| **T4** | Giải nén SquashFS trực tiếp từ `factory.bin`, kiểm tra đủ `luci`, `uhttpd`, `dropbear`, `mt76.ko`, `mt7603e.ko`, `mt7615e.ko`, `mt7615-common.ko`, `mt7603_e1/e2.bin`, `mt7663_n9/pr2h_rebb.bin`, `nanddump`/`flash_erase`/`mtd`, script mạng/LED/`sysupgrade`/`zte-return-to-stock`, không còn `11-mt76-caldata`, kiểm tra `sh -n`, xác nhận ELF **soft-float ABI** và chạy `busybox` OpenWrt dưới `qemu-arm` | Thiếu tệp bắt buộc hoặc sai ABI sẽ dừng `FAIL` | **Đạt** |
| **T5** | Giải nén XZ `vmlinux` trong `factory.bin` xác nhận có `zte-dualslot` và **không chứa `squashfs-split`**; kiểm tra nhị phân `mt76.ko`/`mt7603e.ko`/`mt7615-common.ko` (`mt76_get_mtd_eeprom_by_magic` + `outer_io_lock`/`outer_io_unlock`); kiểm tra bất biến `platform.sh` & `zte-return-to-stock`; chạy live `busybox` OpenWrt trên `qemu-arm` kiểm tra cả `h196a_verify_hdr_file` (`crc1+crc2`) và `h196a_verify_hdr_cspboot` (`flag==0 + crc1`, chấp nhận factory Slot A `c2=False`) | Header hỏng `crc2` bị `h196a_verify_hdr_file` từ chối; header hỏng `crc1` bị `h196a_verify_hdr_cspboot` từ chối | **Đạt** |
| **VM (`qemu-system-arm`)** | Khởi động đầy đủ OpenWrt Linux 6.18.66 ARMv7 trên ảnh dump SPI-NAND 128 MiB thật (đã nạp `factory.bin` qua `/bin/fw_flashing` gốc `C10`, mô phỏng 128 KiB eraseblock + OOB + bad block thật tại `0x1000000`): xác minh nguyên bản `zte_dualslot.c` tạo đúng 11 phân vùng sạch (`mtd0..mtd10`), mount SquashFS `mtd6` (`/rom`), định dạng & mount JFFS2 overlay thật trên `mtd8` (`16,3 MiB`), bảo toàn `header` (`mtd7`), khởi chạy `procd`/`ubusd`/`rpcd`/`netifd`/`dropbear`/`uhttpd`, đọc `tag`/`wifi` (`0x7603`/`0x7663`), chạy sống `sysupgrade -T` + `h196a_do_upgrade` kèm `UPGRADE_BACKUP` (`serial 3→4`, đọc `peer_slot serial=2`), và chạy sống `zte-return-to-stock` | Khởi động VM đã phát hiện và vá 2 lỗi thật: (1) `CONFIG_MTD_SPLIT_SQUASHFS_ROOT=y` tạo `mtd7 "rootfs_data"` `MTDPART_SIZ_FULL` đè lên ZTE `header`; (2) `set -eu` trong `zte-return-to-stock` dừng lỗi tại `$IPKG_INSTROOT` trong `/lib/functions.sh`. Ngoài ra dịch ngược U-Boot/cspd từ 5 bản dump thật (`C3`/`C6`/`C10`/`C13`/`C18`) xác nhận: `pdt_getimgindex` chỉ kiểm `flag==0 + magic + crc1`; `C3..C13` chấp nhận `signlen=0` qua Web UI (`V9.0.0C99_OWRT` vượt `downUpgradeCheck`); riêng `C18` bật kiểm RSA trong `cspd` (`VerifySign=-1`) nhưng U-Boot `C18` vẫn tắt `CSPBOOT_VERIFY_SIGN_XXX` | **Đạt (giả lập VM)** |

## 5. Trạng thái đối chiếu theo `goal.md` (trung thực trước khi phát hành)

| Tiêu chí trong `goal.md` | Trạng thái hiện tại | Ghi chú |
|---|---|---|
| Build tái lập | **Đạt (xuyên môi trường)** | Đã xác minh 2 cây độc lập khác path/user/host/TZ cho 3/3 tệp trùng khớp bit-for-bit (`0 B` khác biệt); manifest lưu tại [h196a-v9.manifest](h196a-v9.manifest) |
| Kiểm định tĩnh, rà soát sâu & giả lập (T0–T5) | **Đạt** | Đã chứng minh trên chính `/bin/cspd` & `/bin/fw_flashing` gốc và `busybox`/`mt76` OpenWrt dưới `qemu-arm` |
| Khởi động thử trên bo thật (`initramfs` / UART) | **Chưa chạy** | Cần bo H196A V9 thật |
| Lưu trữ & phục hồi trên bo thật | **Chưa chạy** | Cần sao lưu NAND và thử `zte-return-to-stock` trên bo thật |
| Cài từ trang web ZTE trên bo thật | **Chưa chạy** | Cần nạp `factory.bin` qua trình duyệt trên bo chạy `V9.0.0C8_VN1` thật |
| Mạng, LuCI, SSH, LED, nút bấm trên bo thật | **Chưa chạy** | Cần đo thông lượng & kiểm tra từng jack vật lý trên bo thật |
| Wi-Fi 2,4 GHz (MT7603E) & 5 GHz (MT7613E/MT7663) trên bo thật | **Chưa chạy** | Cần kiểm chứng log tải factory EEPROM từ `wifi` MTD và stress test ổn định link PCIe 5 GHz trên bo H196A V9 thật |
| Độ ổn định 24h + 10 cold boot + 10 reboot + vòng lặp `sysupgrade` | **Chưa chạy** | Bắt buộc đạt trước khi công bố ở mục GitHub Releases |

**Không xuất bản GitHub Release** cho đến khi các mục trên bo thật đạt đủ bằng chứng theo [goal.md](../goal.md).
