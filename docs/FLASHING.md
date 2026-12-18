# Hướng dẫn nạp, nâng cấp & phục hồi OpenWrt cho ZTE ZXHN H196A V9

Firmware này đã được **kiểm chứng chạy thực tế trên thiết bị thật** (ZTE ZXHN H196A V9.1.0, firmware gốc `V9.0.0P4_VN2`), đồng thời vượt qua đầy đủ bộ kiểm định tự động **T0–T5** (`cspd` + `fw_flashing` gốc, giả lập SoC ZX279128S, kiểm thử an toàn `sysupgrade` & `zte-return-to-stock`).

---

## 1. Tệp ảnh phát hành & SHA-256

Tải tại **[GitHub Releases](https://github.com/gianguyen14/h196a-openwrt/releases/latest)** và đối chiếu mã SHA-256 trước khi nạp:

| Tệp | Kích thước | SHA-256 | Mục đích |
|---|---:|---|---|
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin` | 9.306.644 B (8,88 MiB) | `e23434d7af00f2b8610965830866b748c5622269a92c61d9bdb6bf74cab1dbb9` | Nạp lần đầu từ Web UI firmware ZTE gốc |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin` | 8.581.389 B (8,18 MiB) | `61b867d5b2b600bbb9306076ca1a5a8f476ffef1284126894bf3021869ebbaee` | Nâng cấp khi đang chạy OpenWrt (có read-back verify) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` | 8.177.821 B (7,80 MiB) | `58048fcbda7e1835e665625b11f6f41922bc47f98611b42a3bb97cd4927a392e` | Chạy thử trên RAM qua U-Boot TFTP (cần dây UART) |

## 2. Ma trận tương thích nạp từ Web UI ZTE gốc

| Phiên bản firmware ZTE gốc | Nạp trực tiếp qua Web UI | Ghi chú |
|---|---|---|
| `V9.0.0P4_VN2` (H196A V9.1.0, 3 cổng) | **Đã xác nhận trên máy thật** ✅ | Nạp thẳng qua Web gốc, giữ nguyên slot stock `V9.0.0P4_VN2` |
| `V9.0.0C3_VN1` .. `V9.0.0C13_VN1`, `V9.0.0P3_ZT196` | **Hỗ trợ** | `VerifySign` cho phép `signlen=0`; `V9.0.0C99_OWRT` vượt `downUpgradeCheck` |
| `V9.0.0C18_VN1` | **Không qua Web UI** | `/bin/cspd` của `C18` bật kiểm tra chữ ký RSA (bị từ chối ở web, không brick); cần nạp qua U-Boot TFTP hoặc mạch nạp SPI-NAND |

---

## 3. Cách 1: Nạp trực tiếp qua Web UI firmware ZTE gốc (không cần tháo máy)

### Chuẩn bị
1. **Rút dây mạng nối từ router chính vào cổng WAN của H196A ra tạm thời** (tránh trùng dải `192.168.1.x` sau khi khởi động lại).
2. Cắm **cáp Ethernet** từ máy tính trực tiếp vào **cổng LAN** của H196A (**không nạp qua Wi-Fi**), tắt tạm Wi-Fi trên máy tính.
3. Đối chiếu SHA-256 tệp `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin`.

### Các bước nạp
1. Đăng nhập trang quản trị ZTE gốc (`http://192.168.1.1`) bằng tài khoản quản trị.
2. Vào **Management & Diagnosis → System Management → Software Upgrade**.
3. Chọn tệp **`openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin`** → bấm **Upgrade** → xác nhận **OK**.
4. **Tuyệt đối không rút nguồn trong 2–4 phút:**
   - Firmware gốc ghi OpenWrt vào **slot dự phòng** (giữ nguyên toàn bộ `bootloader`, `tag`, `wifi`, cấu hình và slot stock ZTE hiện tại), rồi tự khởi động lại.
   - Lần boot đầu tiên OpenWrt tự động định dạng phân vùng `rootfs_data` sang **UBI + UBIFS `/overlay`** (qua `79_h196a_rootfs_data`), loại bỏ hoàn toàn lỗi hỏng on-die ECC `-74` của JFFS2 trên Winbond W25N01GV và chống mất cấu hình khi rút điện đột ngột (mất thêm ~15–20 giây ở lần boot đầu).

### Xử lý lỗi `"File upload failed."` trên Chrome/Edge
Trình quản lý web đời 2017 của ZTE đẩy tệp qua `<iframe>` ẩn, dễ bị Chrome/Edge đời mới hủy ngay lập tức (chưa gửi file lên router, hoàn toàn an toàn). Nếu gặp lỗi này:
- **Cách dễ nhất:** mở trang quản trị ZTE bằng trình duyệt **Firefox** và nạp bình thường.
- **Cách ngay trên Chrome:** tại trang **Software Upgrade**, bấm **F5 tải lại trang**, bấm **Choose File** chọn sẵn `factory.bin` (chưa bấm Upgrade), rồi mở **F12 → Console** dán đoạn sau và nhấn **Enter**:
  ```js
  (async () => {
    const f = document.getElementById('VersionUpload')?.files?.[0];
    const tok = document.getElementById('TOKEN_UPLOAD')?.value;
    if (!f || !tok) return console.error('Chưa chọn file hoặc chưa đúng trang Software Upgrade');
    const allow = await fetch('/?_type=menuData&_tag=updownload_prevent_ctl.lua&sessToken=' + tok, { credentials: 'same-origin' });
    console.log('ALLOW:', allow.status, await allow.text());
    const fd = new FormData();
    fd.append('VersionUpload', f, f.name);
    const r = await fetch('/?_type=menuData&_tag=do_firmware_upgrade.lua&_sessionTOKEN=' + tok, { method: 'POST', body: fd, credentials: 'same-origin' });
    console.log('UPLOAD:', r.status, await r.text());
    if (typeof queryUpgradeStatus === 'function') queryUpgradeStatus();
  })();
  ```
  Khi thấy `UPLOAD: 200 {"IF_ERRORID":0}`, chờ 2–4 phút cho router tự flash và khởi động lại.

---

## 4. Bước bắt buộc sau khi nạp: Xác nhận giữ OpenWrt (Trial-Boot 15 phút)

- Khi OpenWrt lên lần đầu, **đèn LED đỏ (`red:status`) sẽ nhấp nháy chậm (`0,5s`)** báo đang ở chế độ dùng thử an toàn **15 phút**.
- Truy cập giao diện LuCI tại **`http://192.168.1.1`** (tài khoản `root`, mật khẩu để trống).
- **Xác nhận giữ OpenWrt trong vòng 15 phút** bằng **1 trong 2 cách**:
  - **Cách A (nút vật lý, nhanh nhất):** bấm nút **WPS** trên thân router.
  - **Cách B (SSH):** `ssh root@192.168.1.1` rồi chạy:
    ```sh
    h196a-trial-keep
    ```
  - Khi **đèn đỏ tắt** nghĩa là đã lưu khóa `/etc/h196a-trial-committed` bền trên **UBIFS `/overlay`** (và được tự động giữ lại khi `sysupgrade` về sau).
- **Nếu không vào được `192.168.1.1`:** **đừng tắt nguồn**, cứ chờ đủ **15 phút** để `h196a-trial` tự động xóa header OpenWrt và khởi động lại về firmware ZTE gốc.

### Cấu hình cơ bản sau khi vào được OpenWrt
1. **Đặt mật khẩu quản trị:** **System → Administration** → đặt mật khẩu `root`.
2. **Đổi IP LAN nếu cắm sau router chính `192.168.1.x`:** **Network → Interfaces → LAN → Edit** → đổi IPv4 thành **`192.168.2.1`** (hoặc `192.168.10.1`) → **Save & Apply**, sau đó mới cắm dây WAN lên router chính.
3. **Bật Wi-Fi 2,4 GHz & 5 GHz:** **Network → Wireless** → chọn **Country Code = `VN`** cho cả 2 băng tần, đặt mật khẩu **WPA2-PSK** và bấm **Enable**.
4. **Tăng tốc NAT (tùy chọn):**
   - **Software Flow Offloading** và **Packet Steering 2 nhân** đã được bật sẵn mặc định (`99-h196a-tuning`).
   - Sau khi router đã chạy ổn định, có thể bật thêm **Hardware flow offloading (IPv4 PPE)** tại **Network → Firewall** → *Save & Apply* (hỗ trợ 384 luồng IPv4 TCP/UDP, tràn bảng tự fallback CPU; IPv6 và PPPoE giữ trên CPU). Kiểm tra trạng thái bằng:
     ```sh
     find /sys/kernel/debug -name dma_state -exec grep ppe {} +
     ```

---

## 5. Nâng cấp OpenWrt & Quay về firmware ZTE gốc

### Nâng cấp khi đang chạy OpenWrt
- Vào LuCI **System → Backup / Flash Firmware → Flash image...** và nạp tệp **`openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin`** (hoặc chạy `sysupgrade /tmp/sysupgrade.bin` qua SSH).
- Quá trình chỉ ghi đè **trong slot OpenWrt hiện tại**, giữ nguyên cấu hình (gồm cả `/etc/h196a-trial-committed`) và **không bao giờ chạm tới slot firmware ZTE gốc (`peer_slot`)**.
- Sau khi ghi NAND, `platform.sh` tự đọc kiểm ngược CRC32 (`read-back verify`), nếu lỗi sẽ tự thử ghi lại 1 lần từ RAM hoặc xóa header mới để U-Boot tự quay về firmware gốc.

### Quay về firmware ZTE gốc
SSH vào OpenWrt và chạy:
```sh
# Bước 1: Kiểm tra chỉ-đọc xem slot firmware ZTE gốc còn hợp lệ không
zte-return-to-stock

# Bước 2: Xác nhận xóa header OpenWrt và khởi động lại về ZTE gốc
zte-return-to-stock --confirm-erase
```
*(Lưu ý: Khi đang chạy OpenWrt, slot stock `peer_slot` luôn nguyên vẹn. Chỉ **sau khi đã quay về firmware ZTE gốc** và để chạy quá ~5 phút, tiến trình `/bin/syn_version` của ZTE sẽ đồng bộ chép stock đè lên slot OpenWrt — muốn quay lại OpenWrt sau đó chỉ cần nạp lại `factory.bin`.)*

---

## 6. Cứu hộ khi không có dây UART (Failsafe nút Reset)

- **Vào Failsafe khi lỡ cấu hình sai mạng / tường lửa:**
  1. Cắm cáp Ethernet vào cổng **LAN1** (rút dây WAN), đặt IP tĩnh máy tính **`192.168.1.2 / 255.255.255.0`**.
  2. Tắt bật nguồn router; khi đèn bắt đầu khởi động, **nhấp liên tục nút Reset** cho tới khi **đèn đỏ nháy rất nhanh**.
  3. Kết nối `ssh root@192.168.1.1` (không mật khẩu):
     - Khôi phục OpenWrt về mặc định: `mount_root && firstboot -y && reboot -f`
     - Quay về firmware ZTE gốc: `mount_root && zte-return-to-stock --confirm-erase`
- **Tái kích hoạt Trial-Boot 15 phút (khi đã lỡ bấm WPS nhưng vẫn muốn tự về stock mà không cần mạng):**
  - Lúc OpenWrt đang chạy bình thường, **bấm giữ nút Reset 8–10 giây** → OpenWrt tự `factoryreset` xóa file khóa và khởi động lại → đèn đỏ sẽ nhấp nháy chậm lại → **không bấm WPS**, chờ 15 phút router tự quay về firmware ZTE gốc.

---

## 7. Cách 2: Chạy thử trên RAM qua UART + U-Boot TFTP (dành cho dev / `C18`)

1. Nối USB-TTL **3.3V** (`RX`/`TX`/`GND`, không nối `VCC`), mở serial `115200 8N1`.
2. Đặt IP tĩnh máy tính **`192.168.1.100/24`**, cắm vào cổng LAN, chạy TFTP server với tệp `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` (đổi tên ngắn `openwrt.uImage`).
3. Cấp nguồn router, nhấn phím **`1`** khi thấy `*** Press 1 means entering boot mode***` rồi gõ:
   ```text
   setenv ipaddr 192.168.1.1
   setenv serverip 192.168.1.100
   tftp 0x44008000 openwrt.uImage
   bootm 0x44008000
   ```
4. Router chạy OpenWrt hoàn toàn trong RAM (không ghi flash); tắt bật nguồn sẽ trở về firmware ZTE gốc.

---

## 8. Ghi chú phần cứng đã biết

- **Wi-Fi 5 GHz (`MT7613BE / MT7663`) & 2,4 GHz (`MT7603E`):**
  - Trên các lô `C6`/`C10`/`C18` có sẵn EEPROM calibration trong phân vùng `wifi` (`0x0` cho 2,4 GHz, `0x20000` cho 5 GHz), driver tự nạp qua `nvmem-layout` / `mt76_get_mtd_eeprom_by_magic`.
  - Trên các lô có phân vùng `wifi` trống `0xFF` (như H196A V9.1.0 `V9.0.0P4_VN2`), driver giữ nguyên toàn bộ byte trim trong eFuse nội bộ của chip và áp target power 5 GHz bảo thủ `18 dBm/chain` (`21 dBm` 2×2, tự giới hạn theo `regulatory.db`) để tránh bị kẹt `3 dBm`.
- **RAM báo ~60% trên LuCI:** Kernel nhánh `sanechips` giữ riêng `32 MiB` CMA (`CONFIG_CMA_SIZE_MBYTES=32`) cho DMA nên mục *Total Available* trên LuCI trừ đi vùng này; bộ nhớ thực tế (`free`) vẫn còn dư ~40 MiB Free + ~20 MiB Cache, chạy ổn định cho router/AP 128 MiB RAM.
- **Watchdog phần cứng ZX279128S:** Chưa có driver mainline cho bộ watchdog phần cứng riêng của ZX279128S (khởi động lại mềm `reboot` hoạt động bình thường qua `syscon-reboot` trên `topcrm`).
