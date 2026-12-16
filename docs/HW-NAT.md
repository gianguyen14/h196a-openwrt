# HW NAT trên ZXHN H196A V9

**Đã xác nhận thành phần trong image và lệnh bật/tắt driver. Chưa đo được chuyển tiếp gói qua phần cứng.** Ngày 16/12/2026. [Kết quả QEMU](ppe-vm.json) · [Kiểm thử hồi quy](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49816075831) · [Build có kiểm tra PPE](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49815764117)

## Firmware C8_VN1

Đã giải nén gói gốc, kiểm tra CRC JFFS2, đọc cấu hình kernel và đối chiếu bảng ký hiệu ELF. Không cần nạp module hoặc đăng nhập modem.

| Thành phần | Bằng chứng |
|---|---|
| Linux 4.1.25 | Bật CONFIG_CSPKERNEL_FFE, CONFIG_CSPKERNEL_FFE_NPU và CONFIG_CSPKERNEL_SUPPORT_8K_FAST_ENTRY. CONFIG_CSPKERNEL_HARDWARE_SPEEDUP tắt. Riêng cờ cuối không đủ kết luận về đường NPU. |
| /kmodule/switch.ko | Có npu_drv_create_flow, npu_drv_refresh_flow, npu_drv_delete_flow và bốn mô tả khả năng L3 IPv4 TCP/UDP hai chiều. Tham chiếu ffe_learn_skb, ffe_receive_skb, npu_register_driver. Có tên tương ứng trong kernel. |
| /kmodule/tm.ko | Định nghĩa spa_set_hashram, tm_hash_mode_set, zte_api_pp_global_init mà switch.ko tham chiếu. |

Hai module có vermagic 4.1.25 SMP mod_unload ARMv7 và phụ thuộc giao diện riêng của ZTE. Không đưa nhị phân OEM vào Linux 6.18.66. Cờ 8K trong cấu hình gốc không chứng minh có 8.192 mục NAT phần cứng.

## Driver dùng để build

Dự án đã ghim [nguồn Sanechips tại 6b062ab](https://github.com/ghahramani/openwrt/tree/6b062ab3c4248edbb04fabe73045b2429de2ed4b/target/linux/sanechips/files/drivers/net/ethernet/zte). Tác giả driver ghi nhận đã phân tích bảng NPU của firmware gốc. Patch 021 liên kết zx279128s-ppe.o vào zx279128s-eth cùng main và switch. CONFIG_ZX279128S_ETH=y. Driver đăng ký ndo_setup_tc, nhận TC_SETUP_FT và xử lý thêm, xóa, thống kê flow.

- Hỗ trợ đường IPv4 TCP/UDP trên các port switch, sửa địa chỉ và cổng, MAC và TTL. Không suy rộng sang IPv6, đóng gói VLAN, PPPoE hoặc tunnel. Nếu WAN dùng PPPoE, chưa thể hứa có tăng tốc NAT phần cứng.
- Hai vùng băm 256 và 128 vị trí. Chỉ số sửa gói 7 bit, driver dùng 1–127. Mỗi chiều có thể cần một chỉ số riêng. Không diễn giải thành 127 kết nối hai chiều. Có thể hết chỗ sớm do xung đột băm.
- Driver đọc cờ hit để cập nhật thời điểm sử dụng. Cờ bật PPE hoặc số đếm nftables riêng lẻ chưa chứng minh một luồng cụ thể đã đi qua phần cứng.

Build mới yêu cầu rõ kmod-nft-offload ngay từ seed. Kiểm tra XZ trong kernel sysupgrade tìm cả hai thông báo bật/tắt, rồi kiểm tra manifest và ba module trong SquashFS. Đây là kiểm tra thành phần. Giữ nguyên mặc định firewall đến khi có số đo thật.

## Thử với image đã có

Đã thử kernel và root của [run 49766433413](https://github.com/gianguyen14/h196a-openwrt/actions/runs/49766433413) ở 0ae01e1 trên bản sao C18. SHA-256 hai phần nằm trong JSON. Dùng thẳng dữ liệu mô phỏng ở RAM, không chạy trang nâng cấp, không ghi modem. Đã đối chiếu kernel XZ và ba module trong image. lsmod xác nhận nf_flow_table, nf_flow_table_inet và nft_flow_offload được nạp.

| Bước | nftables inet fw4 ft | Thông báo cuối của driver |
|---|---|---|
| Offload phần mềm | Bốn cổng, không có flags offload | Chưa bật |
| Yêu cầu phần cứng | Bốn cổng, flags offload | enabled |
| Reload lần nữa | Giữ nguyên cờ và cổng | enabled |
| Quay lại phần mềm | Cờ phần cứng biến mất | disabled |
| Hoàn tác UCI, reload | Không còn flowtable thử | disabled |

Cả bốn cổng là wan, lan1, lan2, lan3. Lúc kích hoạt lần đầu, log có chuỗi enabled, disabled, enabled. Sau reload không có sự kiện mới. Không thấy panic hoặc Oops. QEMU chỉ mô phỏng thanh ghi sẵn sàng, chưa thực hiện tra bảng, DMA hay chuyển tiếp. Không có xác nhận tạo flow NAT thực tế.

## Chạy lại

Dùng thư mục riêng ngoài Git với [môi trường VM](../vm/README.md). Bộ kiểm tra gốc cần readelf. Bộ kiểm tra VM chỉ dùng các đĩa QEMU-ONLY của CI và dump riêng. Không thực hiện uci commit.

```sh
python3 scripts/extract-stock-evidence.py "$lab/c8.bin" --extract-dir "$lab/stock"
python3 scripts/check-stock-ppe.py "$lab/stock"
python3 vm/ppe.py --qemu "$board" --components "$lab/parts" "$lab/c18.zip"
```

Bước nghiệm thu còn thiếu trên bo thử là đặt hai máy ở WAN IPv4 Ethernet không gắn thẻ và LAN, chạy TCP/UDP hai chiều, so sánh tắt offload, offload phần mềm và phần cứng. Xác nhận ánh xạ NAT ở máy WAN, trạng thái HW_OFFLOAD trong conntrack nếu có và dấu hit của driver. Đo thông lượng, mất gói và tải CPU, sau đó kiểm tra xóa flow, reload firewall và quay về phần mềm. Không chạy iperf ngay trên router để kết luận tốc độ chuyển tiếp.
