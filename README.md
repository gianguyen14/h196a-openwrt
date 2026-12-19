# OpenWrt cho ZTE ZXHN H196A V9

Firmware OpenWrt (Linux **6.18.66 SMP** + **LuCI**) dành cho router Wi-Fi AC1200 **ZTE ZXHN H196A V9** (phần cứng V9.0.0 4 cổng và V9.1.0 3 cổng, SoC Sanechips ZX279128S).

- **Đã kiểm chứng chạy thực tế trên thiết bị thật** (H196A V9.1.0 chạy firmware gốc `V9.0.0P4_VN2`).
- **Cài đặt trực tiếp qua giao diện Web firmware ZTE gốc** — không cần tháo vỏ, không cần hàn dây UART/Serial.
- **Giữ nguyên firmware ZTE gốc ở slot dự phòng (`peer_slot` chỉ-đọc)** — luôn có thể quay về firmware gốc an toàn.

👉 **[Tải bản phát hành mới nhất (Releases)](https://github.com/gianguyen14/h196a-openwrt/releases/latest)** · **[Hướng dẫn nạp & phục hồi chi tiết](docs/FLASHING.md)**

---

## Thông số phần cứng & trạng thái hỗ trợ

| Thành phần | Thông số phần cứng | Trạng thái trên bo thật |
|---|---|---|
| **CPU / RAM** | Sanechips ZX279128S (2× ARM Cortex-A9) · 128 MiB RAM | ✅ 2/2 nhân SMP online, L2C-310 chống deadlock |
| **Flash SPI-NAND** | 128 MiB (Winbond W25N01GV, 2 KiB page / 128 KiB EB) | ✅ Dual-Slot động (**UBI + UBIFS `/overlay`**, không ghi OOB 2 lần, chống lỗi ECC `-74` & chống mất cấu hình khi rút điện) |
| **Ethernet** | 4× GEPHY nội (`wan` + `lan1–lan3`, V9.1.0 dùng 3 cổng) | ✅ Hoạt động ổn định, đọc MAC gốc từ phân vùng `tag` |
| **Wi-Fi 2,4 GHz** | MediaTek MT7603E (PCIe Gen.1 x1, `14c3:7603`) | ✅ AP 20 dBm, đọc caldata `wifi` hoặc fallback eFuse |
| **Wi-Fi 5 GHz** | MediaTek MT7613BE / MT7663 (PCIe Gen.1 x1, `14c3:7663`) | ✅ VHT80 đạt `546 MBit/s`, hỗ trợ 802.11s Mesh SAE (`wpad-mesh-mbedtls`) + `batman-adv` |
| **LED & Nút bấm** | 3 LED trạng thái (Đỏ/Xanh lá/Xanh dương) · Reset & WPS | ✅ Hoạt động đầy đủ (Failsafe Reset + WPS xác nhận Trial-Boot) |
| **Tăng tốc NAT** | Software Flow Offload + Packet Steering · IPv4 PPE HW-NAT | ✅ Software Offload bật sẵn · IPv4 PPE có sẵn trong nhân (mặc định tắt, bật tay trong LuCI) |
| **An toàn & Rollback** | Dual-Slot + Trial-Boot 15 phút + Read-back Verify | ✅ Giữ nguyên stock gốc, tự hoàn tác sau 15 phút nếu chưa xác nhận |

---

## Tải file & kiểm tra SHA-256

Tải tại trang **[Releases](https://github.com/gianguyen14/h196a-openwrt/releases/latest)**:

| Tệp | Kích thước | SHA-256 | Công dụng |
|---|---:|---|---|
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-factory.bin` | 9.306.644 B (8,88 MiB) | `1a641c849eb25f2076edf73b807e8cc5fa7df8ec936c0649ba35c8f1d3bcf0a6` | Nạp lần đầu từ trang Web firmware ZTE gốc |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-squashfs-sysupgrade.bin` | 8.581.389 B (8,18 MiB) | `fe96773b1d8d71a9ca23ae7a8c0d68cff18ade581441885ed7b5106c4cdc46ca` | Nâng cấp khi router đang chạy OpenWrt |
| `openwrt-sanechips-generic-zte_zxhn-h196a-v9-initramfs.uImage` | 8.177.189 B (7,80 MiB) | `c02d5cc2dbd1f1e1c1355fdee79897bc910f902d077d35b29f8170a59eccb65c` | Chạy thử trên RAM qua U-Boot TFTP (cần dây UART) |

---

## Cài đặt nhanh (không cần tháo máy)

> Xem hướng dẫn đầy đủ từng bước, xử lý sự cố và cách quay về firmware gốc tại **[docs/FLASHING.md](docs/FLASHING.md)**.

1. **Cắm dây LAN** từ máy tính vào cổng LAN của H196A (**rút dây nối router chính ra tạm thời**, không nạp qua Wi-Fi).
2. Đăng nhập trang quản trị ZTE gốc (`http://192.168.1.1`) → **Management & Diagnosis → System Management → Software Upgrade**.
3. Chọn tệp **`*-squashfs-factory.bin`** → bấm **Upgrade** và chờ **2–4 phút** (không rút điện).
   - *Mẹo:* Nếu Chrome/Edge đời mới báo `"File upload failed."` ngay lập tức (do script iframe đời 2017 của ZTE), hãy dùng **Firefox** hoặc dùng đoạn `FormData + fetch()` trong [docs/FLASHING.md](docs/FLASHING.md#xử-lý-lỗi-file-upload-failed-trên-chromeedge).
4. **Xác nhận giữ OpenWrt trong 15 phút đầu (Trial-Boot):**
   - Lần đầu khởi động vào OpenWrt, **LED đỏ sẽ nhấp nháy chậm (`0,5s`)**.
   - Truy cập **`http://192.168.1.1`** (tài khoản `root`, mật khẩu để trống).
   - Xác nhận giữ OpenWrt bằng cách **bấm nút WPS trên router** hoặc chạy lệnh `h196a-trial-keep` qua SSH → **LED đỏ tắt** là hoàn tất!
   - Nếu không vào được mạng, **cứ để yên 15 phút** — router sẽ tự quay về firmware ZTE gốc.
5. Vào **System → Administration** đặt mật khẩu `root`, vào **Network → Wireless** chọn **Country Code = `VN`**, đặt mật khẩu WPA2-PSK và bật 2 băng tần Wi-Fi.

---

## 4 lớp bảo vệ chống brick

1. **Giữ nguyên firmware gốc (`peer_slot` read-only):** `bootloader`, `tag` (MAC), `wifi` (caldata), `usercfg`, `defcfg` và slot chứa firmware ZTE gốc đều bị khóa **chỉ-đọc ở tầng kernel** (`flags=0x0`).
2. **Trial-Boot 15 phút tự hoàn tác:** Lần đầu sau khi nạp `factory.bin`, nếu không xác nhận giữ (WPS / `h196a-trial-keep`), router tự chạy `zte-return-to-stock --confirm-erase` để về firmware ZTE gốc.
3. **OpenWrt Failsafe bằng nút Reset:** Không cần dây UART — nhấp nút Reset lúc khởi động tới khi LED đỏ nháy nhanh để vào shell cứu hộ `192.168.1.1` (`firstboot` hoặc quay về stock).
4. **Sysupgrade an toàn trong slot:** Ghi theo thứ tự header-cuối, tự đọc ngược kiểm tra CRC32 sau khi ghi (`read-back verify`), lỗi sẽ tự ghi lại 1 lần từ RAM hoặc xóa header mới để U-Boot fallback sạch về stock.

---

## Tự build từ mã nguồn (Linux)

Toàn bộ mã nguồn phát triển tập trung trên duy nhất nhánh **`main`** và không cần tệp firmware ZTE độc quyền để build:

```sh
bash scripts/prepare-h196a.sh ../openwrt-h196a
make -C ../openwrt-h196a -j8 download
make -C ../openwrt-h196a -j"$(nproc)"
python3 scripts/check-full.py ../openwrt-h196a/bin/targets/sanechips/generic
```

Ảnh đầu ra nằm tại `../openwrt-h196a/bin/targets/sanechips/generic/` (gồm `*-factory.bin`, `*-sysupgrade.bin`, `*-initramfs.uImage`).

---

## Tài liệu kỹ thuật & kiểm định

- [Hướng dẫn nạp, nâng cấp, bật HW-NAT & quay về stock](docs/FLASHING.md)
- [EasyMesh (prplMesh 6.0.1) — backhaul 5 GHz không dây](docs/EASYMESH-PRPLMESH.md)
- [Tăng tốc NAT phần cứng (IPv4 PPE) và phép thử fw4](docs/HW-NAT.md)
- [Báo cáo kỹ thuật ZTE H196A V9 & phân tích phần cứng](docs/Bao-cao-ZTE-H196A-V9-OpenWrt.md)
- [Đối chiếu 5 bản dump SPI-NAND (C3, C6, C10, C13, C18)](docs/NAND-dumps.md)
- [Bằng chứng build & kiểm định tự động T0–T5](docs/Build-and-Verification-Evidence.md)
- [Giả lập QEMU ZX279128S](docs/VM-lab-2026-12-16.md) · [Mục tiêu dự án](goal.md)
