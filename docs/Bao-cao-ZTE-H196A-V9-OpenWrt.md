# ZTE ZXHN H196A V9 — phân tích firmware và khả năng port OpenWrt

- **Ngày kiểm tra:** 14/12/2026
- **Mẫu:** `zxhnh196a_hv900_fv900c8_vn1_firmware(1).bin`
- **Kích thước:** 16.253.716 byte (`0xF80314`, khoảng 15,50 MiB)
- **SHA-256:** `7148b5742d697c3aea82824727303470b6c33a2291e3b0c88b60a446e362261b`

## Kết luận

**Có cơ sở kỹ thuật để port OpenWrt cho H196A V9.** Kernel gốc và cây thiết bị trong chính file xác nhận SoC **ZTE/Sanechips ZX279128S**, hai nhân ARM Cortex-A9. OpenWrt PR #25469 có target `sanechips/generic` và driver cho SoC này, đã được tác giả kiểm thử trên H3600. Hai port cộng đồng cho H199A và E2631 cũng dùng cùng SoC. Mốc hợp lý là một bản **initramfs riêng cho H196A**, khởi động vào console rồi kiểm tra Ethernet và từng radio.

Chưa tìm thấy profile hoặc image công khai đã kiểm chứng cho đúng H196A V9 trong các nguồn đã kiểm tra. Báo cáo này xác minh file và đọc mã nguồn tham chiếu. Trạng thái build và boot của bản H196A vẫn chưa được kiểm chứng trên thiết bị. Image H3600, H199A và E2631 có cấu hình bộ nhớ, cổng mạng và bố cục flash riêng của từng bo.

## 1. Firmware gốc

Mọi offset bên dưới tính từ đầu **file cập nhật**. Các địa chỉ vật lý trên NAND cần lấy từ máy thật.

| Offset | Dữ liệu | Kết quả |
|---|---|---|
| `0x000000` | Magic ngoài | `99999999 44444444 55555555 AAAAAAAA`. Nhận dạng “OpenPGP” của lệnh `file` là nhận nhầm magic. |
| `0x000114` | Header phiên bản dài 512 byte | Phiên bản `V9.0.0C8_VN1` ở `0x124`, model `ZXHN H196AV9` ở `0x180`, chuỗi ngày build `20210130170756` ở `0x1BC`. |
| `0x000314` | Marker ZTE dài 32 byte | Cùng dạng marker dùng trong mã nguồn H3600. Từ đây đến cuối file có `0xF80000` byte, khớp trường kích thước trong header. |
| `0x000334` | Legacy uImage | Linux/ARM/kernel. Dài `0x2F7256` gồm header 64 byte. Địa chỉ nạp và entry của kernel stock đều là `0x40008000`. |
| `0x000374` | Bắt đầu payload uImage | ARM zImage. Header uImage ghi `compression=none` vì zImage tự giải nén. |
| `0x00691C` | Luồng gzip trong zImage | Giải nén thành công 6.073.664 byte. Kernel `Linux 4.1.25`, SMP, GCC 4.9.3, build ngày 30/01/2021. |
| `0x2F5C04` | DTB nối sau zImage | 6.534 byte, model `ZTE ZX279128S`, compatible `zte,zx279128-smp`, hai node `arm,cortex-a9`. |
| `0x2F758A` | Cuối kernel và DTB, bắt đầu padding | `0x8D8A` byte toàn số 0 trước vùng rootfs. |
| `0x300314` | Vùng rootfs trong gói | `0xC80000` byte (12,50 MiB), kết thúc đúng EOF. Đã xác nhận offset, độ dài và CRC theo các trường trong header. |

### CRC32 đối chiếu trực tiếp

| Vùng | CRC32 tính lại và giá trị lưu |
|---|---|
| Header ZTE từ `0x114` đến trước `0x1B8` | `0x9EE46206` |
| Header ZTE từ `0x114` đến trước `0x310` | `0x4870B341` |
| Toàn bộ legacy uImage | `0xE817C3CD` |
| Vùng rootfs ở dạng lưu trong file | `0x53BD99DE` |
| Header uImage sau khi đặt trường header CRC về 0 | `0xB0583C25` |
| Payload uImage | `0x54485A5E` |

CRC32 xác nhận các vùng khớp với metadata trong mẫu. Cơ chế xác thực gói và ý nghĩa dãy 256 byte từ `0x14` đến `0x113` vẫn chưa được xác minh.

**Rootfs.** Vùng 12,50 MiB có entropy xấp xỉ 8 bit/byte và chứa các khối 16 byte trùng nhau ở cùng căn chỉnh. Dấu hiệu phù hợp dữ liệu mã hóa theo từng khối độc lập, nhưng chưa xác minh thuật toán hay mode trên H196A. Không tìm thấy header SquashFS hay UBI hợp lệ trong vùng đã lưu. Chuỗi `UBI#` tại `0xE7CF91` có byte version `0x36` và các trường tiếp theo không hợp lệ, nên chỉ là trùng magic. Cấu hình nhúng buộc kernel stock mở `/dev/mtdblock8` ở chế độ chỉ đọc với `rootfstype=jffs2`. Vì vậy JFFS2 là định dạng kernel stock mong đợi sau khi qua tầng xử lý của hãng. Chưa trích được cây file rootfs từ gói này.

## 2. Phần cứng và mức độ xác nhận

| Hạng mục | Dữ liệu kiểm được | Cần đối chiếu trên bo thử nghiệm |
|---|---|---|
| SoC | `CONFIG_ARCH_ZX279128S=y`, hai Cortex-A9 trong DTB, `CONFIG_SMP=y`, `CONFIG_NR_CPUS=2` | Revision PCB và nhận dạng trên log boot. |
| RAM | Kernel stock có `CONFIG_CMDLINE_FORCE=y` và `mem=128M`. DTB có cả khai báo 128 MiB và một node 512 MiB. Ảnh tháo máy cộng đồng báo DDR3(L) 128 MiB. | Dùng dung lượng DRAM bootloader báo và `/proc/iomem` để chốt vùng nạp. Node 512 MiB trong DTB không đủ để kết luận dung lượng vật lý. |
| UART | Stock `ttyAMA0,115200n8`, PL011; `serial0` ở `0x94404000`. | Pad TX/GND, mức điện áp và khả năng giữ bootloader trên bo thực tế. |
| Flash | Kernel stock bật `CONFIG_MTD_NAND_ZTE_SPIFC` và tắt hai driver Denali. Ảnh tháo máy cho thấy W25N01GVZEIG, SPI-NAND 128 MiB, page 2 KiB và eraseblock 128 KiB theo Winbond. | NAND ID, ECC/OOB, bad blocks, bảng MTD và vị trí calibration của đúng máy. |
| Ethernet | DTB stock có MDIO tại `0x9A101000` và GEPHY tại `0x9B000000`, cùng các khối xử lý gói ZX279128S. | Mapping từng jack, PHY address, VLAN, MAC và reset. |
| Wi-Fi 2,4 GHz | Ảnh H196A cộng đồng cho thấy **MediaTek MT7603EN**. OpenWrt có `kmod-mt7603`. | PCI ID, EEPROM riêng của radio, công suất và ổn định khi chạy AP. |
| Wi-Fi 5 GHz | Ảnh H196A cộng đồng ghi **MediaTek MT7613EN**. Thiết bị khác dùng MT7613 và H199A cho thấy nhánh `mt7615e` với firmware họ MT7663 là ứng viên. | PCI ID trên H196A, gói firmware, EEPROM, link PCIe/reset và stress test. |
| ABI | Stock ARM EABI có `CONFIG_VFP` tắt. Cấu hình H3600 tham chiếu bật VFP. | Xác nhận CPU features trong `/proc/cpuinfo`. Chọn userspace soft-float cho bản thử cho đến khi VFP được xác minh. |

Ảnh bo và thông tin chip Wi-Fi là bằng chứng từ một H196A cộng đồng. Kernel và DTB là bằng chứng từ gói V9.0.0C8_VN1. Xem [bài tháo máy H196A trên VOZ](https://voz.vn/t/cap-nhat-firmware-home-wifi-mesh-h196a.662355/page-17), [hồ sơ FCC của H196A V9](https://fccid.io/Q78-ZXHNH196AV9) và [datasheet Winbond](https://datasheet.lcsc.com/lcsc/1809200036_Winbond-Elec-W25N01GVZEIG_C88868.pdf).

## 3. Nền mã nguồn để build

| Mã nguồn | Phần đáng dùng lại | Giới hạn khi áp dụng |
|---|---|---|
| [OpenWrt PR #25469 — H3600/H1600](https://github.com/openwrt/openwrt/pull/25469) | Nền đề xuất. ARM `sanechips/generic`, kernel 6.18, SMP, UART, clocks/resets, MDIO/PHY, Ethernet switchdev, SPIFC và PCIe. Đã đọc checkout commit `6b062ab3c4248edbb04fabe73045b2429de2ed4b`. | PR đang mở tại thời điểm tra cứu. Target trong checkout chỉ có profile H3600, kèm alias H1600. DTS, dải RAM, mốc NAND, radio và script upgrade thuộc H3600. |
| [ADCDS/openwrt-zte-h199a](https://github.com/ADCDS/openwrt-zte-h199a) | Tham chiếu gần cho Wi-Fi 5. Port riêng `armsr/armv7`, kernel 6.6.151, đã đọc tại commit `128ae887ac891210ee5d610efd483d983abc4351`. Tác giả báo Ethernet, AP 2,4 GHz với calibration stock và boot NAND hoạt động trên một máy. | 5 GHz mất truy cập PCIe sau khi đã truyền dữ liệu. Bố cục MTD, port map và offset calibration thuộc H199A. |
| [Zlion-Y/zte-e2631-openwrt](https://github.com/Zlion-Y/zte-e2631-openwrt) | Tham chiếu thứ hai về cùng SoC, Ethernet, PCIe và bố cục gói ZTE. Đã đọc checkout `a55e1136f8568e3d702b57fdca2b232dd00e7fe5`. | Dùng radio và bảng flash khác. Phân tích rootfs E2631 gợi ý hướng kiểm tra định dạng H196A nhưng không xác định thuật toán, khóa hay hành vi upgrader của H196A. |

Các driver `mt76` phải được chọn sau khi đọc PCI ID. Cấu hình OpenWrt của Archer A6 v3 là ví dụ cho cặp chip tương tự, ở đó OpenWrt chọn `kmod-mt7603`, `kmod-mt7615e` và firmware MT7663. Chỉ dùng ví dụ này để đối chiếu bộ driver radio. [Patch OpenWrt cho Archer A6 v3](https://lists.infradead.org/pipermail/openwrt-devel/2021-June/035462.html)

### Điểm phải sửa trước bản chạy RAM

- H3600 dùng địa chỉ nạp và entry initramfs `0x48008000` để tránh buffer Ethernet của bootloader. Nếu H196A có 128 MiB bắt đầu ở `0x40000000`, byte cuối là `0x47FFFFFF`. Địa chỉ H3600 vượt dải đó. H3600 còn có vùng ramoops tại `0x4BF00000`. DTS và image recipe cần địa chỉ riêng được kiểm tra cùng log bootloader, vùng reserve, kích thước zImage và kích thước sau giải nén. Địa chỉ `0x40008000` trong stock cũng chưa đủ để suy ra vị trí an toàn cho initramfs lớn hơn.
- Dùng DTB stock để tham chiếu các thanh ghi. Tạo DTS H196A trên SoC DTSI của port mới để dùng đúng binding kernel 6.18. Bỏ các node chỉ thuộc bo H3600 khỏi profile H196A.
- Bring-up PCIe cần kiểm tra clock, reset, PERST, IRQ và tương tác với PL310. PR H3600 mô tả lỗi treo bus khi PCIe đọc đồng thời với thao tác cache. Chạy từng radio trước, rồi chạy cả hai dưới tải. [Chi tiết PR #25469](https://github.com/openwrt/openwrt/pull/25469)

## 4. Lộ trình và tiêu chí kiểm thử

| Mốc | Việc thực hiện | Tiêu chí qua |
|---|---|---|
| 0. Khảo sát trên stock | Thu log UART từ lúc bật nguồn, board ID, RAM, PCI ID, NAND geometry, MTD và cơ chế nạp RAM do bootloader hỗ trợ. | Chốt dải DRAM, các vùng reserve và đường boot RAM khả dụng. |
| 1. Initramfs H196A | Tạo profile và DTS riêng trên commit PR đã ghim. Ban đầu bật UART, timer, minimal userspace và SMP sau khi console ổn định. Tắt thiết bị ngoại vi chưa xác minh và đầu ra cài đặt vào flash. | Log kernel và shell qua UART. OpenWrt thấy đúng RAM. Reboot trở về stock. |
| 2. Ethernet | Đưa driver ZX279128S vào DTS H196A, kiểm tra link và ánh xạ từng jack. Bật VLAN và NAT sau khi kiểm tra lưu lượng hai chiều. | Mọi jack hoạt động đúng vai trò, DHCP và IPv4 ổn định, VLAN và lưu lượng hai chiều qua kiểm thử. Đo riêng switching và routing/NAT. |
| 3. Wi-Fi | Xác nhận PCI ID và đọc calibration gốc của từng radio. Thử 2,4 GHz trước, sau đó 5 GHz. | Hai radio mở được AP cùng lúc, quét và truyền dữ liệu ổn định qua nhiều lần cold boot. |
| 4. Cài đặt lâu dài | Xác định bố cục phân vùng và hành vi cập nhật từ log hoặc bản sao NAND phù hợp với ECC. Xác minh đường phục hồi, MAC và dữ liệu hiệu chuẩn trước khi thiết kế sysupgrade. | Nâng cấp, lưu cấu hình và quay lại stock được kiểm thử trên bo thật. |

Sau khi thêm profile riêng, cấu hình build được tạo bằng `make menuconfig` hoặc `make defconfig`. Chọn target `sanechips/generic` trên nhánh PR đã ghim, bật initramfs, rồi dùng `make download` và `make -j"$(nproc)" V=s`. Kiểm tra header ARM, DTB đúng model, vùng nạp và kích thước trước lần boot đầu. ImageBuilder của bản phát hành không đủ để thêm DTS và driver kernel cho bo mới. [Hướng dẫn build OpenWrt](https://openwrt.org/docs/guide-developer/toolchain/beginners-build-guide)

### Dữ liệu có thể lấy ngay từ máy

Nếu đã có shell stock hợp lệ, các lệnh dưới đây chỉ đọc thông tin. Giữ log UART nguyên đoạn từ lúc bật nguồn đến lúc kernel dò NAND và PCIe. Có thể ẩn địa chỉ MAC và serial trước khi chia sẻ.

```sh
uname -a
cat /proc/cpuinfo /proc/meminfo /proc/iomem /proc/cmdline /proc/mtd
dmesg | grep -Ei 'nand|spinand|mtd|pcie|pci |mt7603|mt7613|mt7663|mdio|phy'
if command -v lspci >/dev/null; then lspci -nn; fi
for d in /sys/bus/pci/devices/*; do
    [ -r "$d/vendor" ] && printf '%s %s %s\n' "${d##*/}" "$(cat "$d/vendor")" "$(cat "$d/device")"
done
```
