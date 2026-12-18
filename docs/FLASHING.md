# Hướng dẫn nạp & phục hồi OpenWrt cho ZTE ZXHN H196A V9 (`openwrt-antigravity`)

> **Cảnh báo thử nghiệm (Pre-release):** Bản build này đã vượt qua đầy đủ bộ kiểm định tự động **T0–T5**, nạp thử bằng chính `/bin/cspd` + `/bin/fw_flashing` gốc dưới `qemu-arm`, boot sống toàn hệ thống trên máy ảo `qemu-system-arm` từ ảnh dump SPI-NAND 128 MiB thật, và đạt tái lập bit-for-bit xuyên môi trường (**P3**). Tuy nhiên, ảnh **chưa được kiểm chứng trên bo H196A V9 vật lý thật**. Nếu có dây USB-TTL (UART 3.3V) hoặc mạch nạp SPI-NAND dự phòng, hãy thử **Cách 2 (RAM boot)** trước khi nạp cố định.

## Tệp ảnh đầu ra (đính kèm trong Release `openwrt-antigravity`)

| Tệp | Kích thước | SHA-256 | Mục đích |
|---|---:|---|---|
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin` | 9.044.500 B (8,63 MiB) | `54c89f9b72e6dabe33d2cda338298c2681d49d702a6eb04d03e05f1f5f85ce2f` | Nạp từ Web UI firmware ZTE gốc (`C3`..`C13`, `P3_ZT196`) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin` | 8.274.189 B (7,89 MiB) | `736cf53076f49f273691197e06ff57d4d6ea1a11a6b6eb2643f3ead22c118b01` | Nâng cấp nội bộ khi đang chạy OpenWrt (có read-back verify + tự retry) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` | 7.897.125 B (7,53 MiB) | `eae03bcbb2ca63609b391336d51291902580eb604852ee371ca3248309c1be11` | Chạy thử trên RAM qua U-Boot TFTP (không ghi flash, yêu cầu UART) |

## Ma trận tương thích nạp từ Web UI gốc

| Phiên bản firmware ZTE gốc | Nạp trực tiếp qua Web UI gốc | Ghi chú kỹ thuật (đã dịch ngược nhị phân) |
|---|---|---|
| `V9.0.0C3_VN1` .. `V9.0.0C13_VN1`, `V9.0.0P3_ZT196` | **Hỗ trợ** | `VerifySign` cho phép `signlen=0`; chuỗi `V9.0.0C99_OWRT` vượt `downUpgradeCheck` |
| `V9.0.0C18_VN1` (tháng 12/2023) | **Không qua Web UI** | `/bin/cspd` của `C18` bật kiểm tra RSA (`VerifySign=-1`), nhưng U-Boot `C18` vẫn tắt kiểm tra chữ ký (`CSPBOOT_VERIFY_SIGN_XXX not enable`) → cần nạp qua U-Boot TFTP hoặc mạch nạp SPI-NAND |

---

## Pre-flight (bắt buộc trước khi nạp 1-phát)

1. **Sao lưu SPI-NAND gốc (nếu có mạch nạp):** đọc và cất an toàn bản dump đầy đủ 128 MiB SPI-NAND (chứa `bootloader`, `tag`/MAC, `wifi` caldata, và firmware stock).
2. **Kiểm tra đúng tệp sẽ nạp:** đối chiếu SHA-256 ở bảng trên và (nếu tự build) chạy lại `python3 scripts/verify-h196a-release.py` đạt đủ **T0–T5** trên đúng tệp `factory.bin` sắp nạp.
3. **Đọc trước cơ chế Trial-boot 15 phút bên dưới:** sau khi nạp `factory.bin` lần đầu, router sẽ nhấp chậm **LED đỏ** trong **15 phút** chờ bạn xác nhận giữ OpenWrt (`h196a-trial-keep` hoặc nhấn nút **WPS**); nếu bạn không xác nhận trong 15 phút, router sẽ tự động quay về firmware ZTE gốc.

---

## Cách 1: Nạp trực tiếp qua Web UI firmware gốc (`C3`..`C13` / `P3_ZT196`)

1. Cắm cáp Ethernet từ máy tính vào **cổng LAN** (cổng 1–3, không cắm cổng WAN).
2. Đăng nhập trang quản trị ZTE gốc (`http://192.168.1.1`).
3. Vào **Management & Diagnosis → System Management → Software Upgrade**.
4. Chọn **`openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin`** → bấm **Upgrade**.
5. **Chờ 2–4 phút và tuyệt đối không rút nguồn:**
   - Firmware gốc sẽ nạp OpenWrt vào **slot còn lại** (không đụng `bootloader`, `tag`, `wifi`, `config`, hay slot stock hiện tại), sau đó tự khởi động lại.
   - Lần boot đầu tiên OpenWrt cần thêm ~20–30 giây để định dạng phân vùng JFFS2 overlay (`16,3 MiB`).
6. **Xác nhận giữ OpenWrt (Trial-boot 15 phút — BẮT BUỘC sau khi nạp `factory.bin`):**
   - Trong lần khởi động đầu sau khi nạp `factory.bin`, **LED đỏ (`red:status`) sẽ nhấp chậm** báo trạng thái dùng thử 15 phút.
   - Truy cập LuCI tại **`http://192.168.1.1`** (tài khoản `root`, mặc định chưa có mật khẩu) hoặc SSH `ssh root@192.168.1.1`.
   - Sau khi xác nhận mạng/LuCI hoạt động bình thường, giữ cố định OpenWrt bằng **1 trong 2 cách** trong vòng **15 phút**:
     - **Cách A (SSH):** chạy `h196a-trial-keep`
     - **Cách B (nút vật lý, không cần mạng/SSH):** nhấn nút **WPS** trên router.
   - LED đỏ sẽ tắt báo đã chốt giữ OpenWrt (cờ `/etc/h196a-trial-committed` được lưu bền trên JFFS2 và được giữ lại tự động khi `sysupgrade`). Nếu không xác nhận trong 15 phút (ví dụ OpenWrt boot được nhưng mất kết nối mạng), router sẽ tự gọi `zte-return-to-stock --confirm-erase` để quay về firmware ZTE gốc ở `peer_slot`.
7. Vào **Network → Wireless** để đặt Country Code (gợi ý **`VN`** cho máy lô Viettel — không hardcode trong firmware), đặt mật khẩu và bật Wi-Fi 2,4 GHz + 5 GHz.
   - *(Lưu ý phần cứng đã cấu hình mặc định: Software Flow Offloading và Packet Steering 2 nhân được bật sẵn ở lần boot đầu qua `99-h196a-tuning`.)*

---

## Cứu khi không có serial (Failsafe nút Reset & Trial-revert)

> **Lưu ý:** **Cách 2 (U-Boot TFTP)** bên dưới **yêu cầu nối dây USB-TTL (UART)**. Nếu bạn **không có dây serial**, đường cứu của bạn là **Trial-boot auto-revert** (ở lần đầu nạp `factory.bin`) và **OpenWrt Failsafe bằng nút Reset** (khi cấu hình mạng/firewall bị hỏng sau này).

### Vào OpenWrt Failsafe bằng nút Reset (không cần serial)
1. Cắm cáp Ethernet từ máy tính vào **cổng LAN** (cổng 1–3).
2. Đặt IP tĩnh cho máy tính: **`192.168.1.2/24`** (subnet mask `255.255.255.0`).
3. Rút nguồn rồi cấp nguồn lại router. Khi thấy LED khởi động chuyển sang giai đoạn boot OpenWrt, **nhấn nhấp liên tục nút Reset** cho tới khi **LED đỏ nhấp nhanh** (đã vào chế độ Failsafe).
4. Kết nối vào router tại **`192.168.1.1`** (`ssh root@192.168.1.1`, hoặc `telnet 192.168.1.1` tùy trạng thái mật khẩu).
5. Trong shell Failsafe:
   - Muốn khôi phục cấu hình OpenWrt sạch về mặc định:
     ```sh
     mount_root
     firstboot -y && reboot -f
     ```
   - Muốn quay về firmware ZTE gốc ngay lập tức:
     ```sh
     mount_root
     zte-return-to-stock --confirm-erase
     ```

---

## Cách 2: Chạy thử trên RAM qua UART + U-Boot TFTP (an toàn nhất, yêu cầu dây UART)

1. Nối USB-TTL **3.3V** (`RX`/`TX`/`GND`, không nối `VCC`), mở serial `115200 8N1`.
2. Đặt IP tĩnh cho máy tính là **`192.168.1.100/24`**, cắm vào cổng LAN, chạy TFTP server phục vụ tệp `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` (đặt tên ngắn `openwrt.uImage`).
3. Cấp nguồn router, nhấn phím **`1`** khi thấy `*** Press 1 means entering boot mode***`.
4. Nhập trong dấu nhắc U-Boot:
   ```text
   setenv ipaddr 192.168.1.1
   setenv serverip 192.168.1.100
   tftp 0x44008000 openwrt.uImage
   bootm 0x44008000
   ```
5. Router boot OpenWrt trong RAM (không đụng flash và không kích hoạt trial-boot); tắt nguồn bật lại sẽ quay về firmware ZTE gốc như bình thường.

---

## Cách 3: Nâng cấp trong OpenWrt & Quay về firmware ZTE gốc

- **Nâng cấp trong OpenWrt:** Nạp tệp **`openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin`** qua LuCI (**System → Backup / Flash Firmware**) hoặc `sysupgrade /tmp/sysupgrade.bin`.
  - Chỉ ghi trong slot OpenWrt hiện tại, giữ nguyên cấu hình (gồm cả cờ `/etc/h196a-trial-committed`) và giữ nguyên slot ZTE gốc (`peer_slot` read-only ở tầng kernel).
  - Sau khi ghi NAND, `platform.sh` tự động đọc kiểm ngược CRC32 của kernel, rootfs và header; nếu phát hiện lỗi ghi/bitflip sẽ tự thử ghi lại 1 lần từ RAM, và nếu vẫn lỗi sẽ xóa block header mới để U-Boot fallback sạch về firmware ZTE gốc.
- **Quay về firmware ZTE gốc:** SSH vào OpenWrt và chạy:
  ```sh
  # Bước 1: Kiểm tra chỉ đọc (xác minh header stock trong peer_slot)
  zte-return-to-stock

  # Bước 2: Xác nhận xóa header slot OpenWrt và khởi động lại về stock
  zte-return-to-stock --confirm-erase
  ```
  *(Lưu ý: `/bin/syn_version` là daemon của **firmware ZTE gốc** — khi đang chạy OpenWrt KHÔNG có tiến trình này nên `peer_slot` chứa stock không bao giờ bị đồng bộ/ghi đè. Rủi ro chỉ xảy ra **sau khi đã quay về stock**: nếu để router chạy stock quá ~5 phút, `syn_version` của stock sẽ tự chép stock đè lên slot OpenWrt, muốn quay lại OpenWrt khi đó phải nạp lại `factory.bin`).*

---

## Phạm vi hỗ trợ & giới hạn phần cứng đã biết

- **Xác nhận chạy thực tế trên bo H196A V9.1.0 (`V9.0.0P4_VN2`, 3 cổng):** Đã xác nhận nạp thành công `factory.bin` qua Web gốc, boot 2/2 nhân Cortex-A9 SMP, JFFS2 `/overlay` 16,3 MiB (tự động dọn rác ECC/OOB của stock ở lần boot đầu qua `79_h196a_rootfs_data`), nút WPS xác nhận `h196a-trial-keep`, Wi-Fi 2,4 GHz (`MT7603E`) + 5 GHz (`MT7663` PCIe Gen.1 x1, `mt7663pr2h_rebb.bin` + `N9 7663mp1827`, VHT80 đạt `546 MBit/s`), và `zte-return-to-stock` xác nhận nguyên vẹn slot stock `V9.0.0P4_VN2` dù `peer_slot` có factory bad block.
- **Lỗi `"File upload failed."` trên Chrome/Edge đời mới khi nạp qua Web ZTE gốc:** Script `AjaxFileUpload` đời 2017 của ZTE đẩy file qua `<iframe>` ẩn có thể bị Chrome/Edge hủy ngay. Nếu gặp lỗi này, hãy dùng **Firefox** hoặc mở trang **Software Upgrade** (F5 tải mới), chọn `factory.bin` rồi dán `FormData + fetch()` vào **F12 → Console** (gọi `updownload_prevent_ctl.lua` và `do_firmware_upgrade.lua` kèm `TOKEN_UPLOAD`).
- **Tăng tốc NAT phần cứng IPv4 PPE (`zx279128s-ppe.c` + `kmod-nft-offload`):** Đã biên dịch sẵn trong nhân (`CONFIG_ZX279128S_ETH=y`) và **mặc định TẮT lúc boot** (`flow_offloading='1'`, `flow_offloading_hw='0'`) để tránh mọi rủi ro treo boot khi chưa có dây serial. Sau khi đã xác nhận máy ổn định (`h196a-trial-keep`), bạn có thể bật thử **Network → Firewall → Hardware flow offloading** trong LuCI (hỗ trợ 384 luồng IPv4 TCP/UDP, overflow tự fallback CPU; IPv6 và PPPoE giữ trên CPU; theo dõi `ppe_active`/`ppe_flows` qua debugfs `dma_state`). Chưa mang `idm.c` (Wi-Fi HW-NAT qua cửa sổ ACP của L2C-310) vào khi chưa có bo thật + UART để kiểm chứng an toàn.
- **Calibration Wi-Fi 2,4 GHz (`MT7603E`):** các máy lô `C6`/`C10`/`C18` có sẵn EEPROM calibration `0x7603` trong phân vùng `wifi` và được nạp tự động; các lô `C3`/`C13` có vùng `wifi+0x0` trống trong flash nên driver `mt7603e` fallback về eFuse (không nhúng blob vendor vào mã nguồn mở; người dùng có thể tự trích offline nếu cần).
- **Watchdog phần cứng ZX279128S (future):** nhánh OpenWrt Sanechips hiện tại chưa có driver/DT node cho watchdog phần cứng ZX279128S nên không bật auto-reboot phần cứng khi treo nhân; cần datasheet và kiểm chứng trên bo thật trong tương lai.
