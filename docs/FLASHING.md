# Hướng dẫn nạp & phục hồi OpenWrt cho ZTE ZXHN H196A V9 (`openwrt-antigravity`)

> **Cảnh báo thử nghiệm (Pre-release):** Bản build này đã vượt qua đầy đủ bộ kiểm định tự động **T0–T5**, nạp thử bằng chính `/bin/cspd` + `/bin/fw_flashing` gốc dưới `qemu-arm`, và boot sống toàn hệ thống trên máy ảo `qemu-system-arm` từ ảnh dump SPI-NAND 128 MiB thật. Tuy nhiên, ảnh **chưa được kiểm chứng trên bo H196A V9 vật lý thật**. Nếu có dây USB-TTL (UART 3.3V) hoặc mạch nạp SPI-NAND dự phòng, hãy thử **Cách 2 (RAM boot)** trước khi nạp cố định.

## Tệp ảnh đầu ra (đính kèm trong Release `openwrt-antigravity`)

| Tệp | Kích thước | SHA-256 | Mục đích |
|---|---:|---|---|
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin` | 9.044.500 B (8,63 MiB) | `8482e9cc71a7d9f19c44336e7476dd40a806ffcfa3365db339ee7fc1d3ef509d` | Nạp từ Web UI firmware ZTE gốc (`C3`..`C13`, `P3_ZT196`) |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin` | 8.263.949 B (7,88 MiB) | `2fc19b0f436e86b105d2a4266b50fa17d2cc0e744d104d3bfdbe12a1d5da5055` | Nâng cấp nội bộ khi đang chạy OpenWrt |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` | 7.895.629 B (7,53 MiB) | `a7dd879efd207cd922c34cd20ffda8c1a66e346a02c950e2579179436177c710` | Chạy thử trên RAM qua U-Boot TFTP (không ghi flash) |

## Ma trận tương thích nạp từ Web UI gốc

| Phiên bản firmware ZTE gốc | Nạp trực tiếp qua Web UI gốc | Ghi chú kỹ thuật (đã dịch ngược nhị phân) |
|---|---|---|
| `V9.0.0C3_VN1` .. `V9.0.0C13_VN1`, `V9.0.0P3_ZT196` | **Hỗ trợ** | `VerifySign` cho phép `signlen=0`; chuỗi `V9.0.0C99_OWRT` vượt `downUpgradeCheck` |
| `V9.0.0C18_VN1` (tháng 12/2023) | **Không qua Web UI** | `/bin/cspd` của `C18` bật kiểm tra RSA (`VerifySign=-1`), nhưng U-Boot `C18` vẫn tắt kiểm tra chữ ký (`CSPBOOT_VERIFY_SIGN_XXX not enable`) → cần nạp qua U-Boot TFTP hoặc mạch nạp SPI-NAND |

---

## Cách 1: Nạp trực tiếp qua Web UI firmware gốc (`C3`..`C13` / `P3_ZT196`)

1. Cắm cáp Ethernet từ máy tính vào **cổng LAN** (cổng 1–3, không cắm cổng WAN).
2. Đăng nhập trang quản trị ZTE gốc (`http://192.168.1.1`).
3. Vào **Management & Diagnosis → System Management → Software Upgrade**.
4. Chọn **`openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin`** → bấm **Upgrade**.
5. **Chờ 2–4 phút và tuyệt đối không rút nguồn:**
   - Firmware gốc sẽ nạp OpenWrt vào **slot còn lại** (không đụng `bootloader`, `tag`, `wifi`, `config`, hay slot stock hiện tại), sau đó tự khởi động lại.
   - Lần boot đầu tiên OpenWrt cần thêm ~20–30 giây để định dạng phân vùng JFFS2 overlay (`16,3 MiB`).
6. Truy cập LuCI tại **`http://192.168.1.1`** (tài khoản `root`, mặc định chưa có mật khẩu) hoặc SSH `ssh root@192.168.1.1`, sau đó vào **Network → Wireless** để đặt mật khẩu và bật Wi-Fi 2,4 GHz + 5 GHz.

---

## Cách 2: Chạy thử trên RAM qua UART + U-Boot TFTP (an toàn nhất)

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
5. Router boot OpenWrt trong RAM; tắt nguồn bật lại sẽ quay về firmware ZTE gốc như bình thường.

---

## Cách 3: Nâng cấp trong OpenWrt & Quay về firmware ZTE gốc

- **Nâng cấp trong OpenWrt:** Nạp tệp **`openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin`** qua LuCI (**System → Backup / Flash Firmware**) hoặc `sysupgrade /tmp/sysupgrade.bin`. Chỉ ghi trong slot OpenWrt hiện tại, giữ nguyên cấu hình và giữ nguyên slot ZTE gốc.
- **Quay về firmware ZTE gốc:** SSH vào OpenWrt và chạy:
  ```sh
  # Bước 1: Kiểm tra chỉ đọc (xác minh header stock trong peer_slot)
  zte-return-to-stock

  # Bước 2: Xác nhận xóa header slot OpenWrt và khởi động lại về stock
  zte-return-to-stock --confirm-erase
  ```
  *(Lưu ý: `/bin/syn_version` là daemon của **firmware ZTE gốc** — khi đang chạy OpenWrt KHÔNG có tiến trình này nên `peer_slot` chứa stock không bao giờ bị đồng bộ/ghi đè. Rủi ro chỉ xảy ra **sau khi đã quay về stock**: nếu để router chạy stock quá ~5 phút, `syn_version` của stock sẽ tự chép stock đè lên slot OpenWrt, muốn quay lại OpenWrt khi đó phải nạp lại `factory.bin`).*
