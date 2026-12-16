# Mục tiêu OpenWrt cho ZTE ZXHN H196A V9

Người dùng tải một file factory, chọn file trên trang cập nhật **firmware ZTE gốc V9.0.0C8_VN1**, chờ máy khởi động lại và truy cập được OpenWrt qua LAN. Quy trình cài đặt thông thường chỉ cần trình duyệt và kết nối mạng. Sau đó người dùng quản trị bằng LuCI, dùng mạng dây và cả hai băng Wi-Fi, nâng cấp bằng sysupgrade và có đường quay lại firmware gốc đã kiểm thử.

Mục tiêu 100% nghĩa là mọi tiêu chí dưới đây có bằng chứng đạt trên đúng revision được công bố. Ghi rõ phiên bản OEM và mã bo đã thử cho từng bản phát hành. Mọi revision khác cần xác minh riêng.

## Điểm xuất phát

[Phân tích gói firmware gốc](docs/Bao-cao-ZTE-H196A-V9-OpenWrt.md) xác nhận ZX279128S, hai nhân Cortex-A9 và cấu hình stock dùng 128 MiB RAM. Chưa có bản cài nào được xác nhận hoạt động trên H196A V9.

## Thử OpenWrt trong máy ảo

[Kết quả ngày 16/12/2026](docs/VM-lab-2026-12-16.md) · [Dữ liệu từng lượt](docs/vm-lab-results.json)

Đã thử riêng hai phần gồm web gốc và khởi động OpenWrt sau khi ghi bằng máy ảo Linux. Đường chuyển từ ZTE sang OpenWrt qua web còn bị chặn.

- [x] Khởi động firmware gốc từ dump trong môi trường cô lập. Xác minh các thiết bị ảo, dịch vụ web ZTE và phân biệt lỗi mô hình với lỗi của image.
- [x] Thử ghi kernel và SquashFS của bản build vào NAND mô phỏng. Đối chiếu dữ liệu đọc lại, các vùng còn lại và kết quả sau khi khởi động mới.
- [x] Kiểm tra init, LuCI và log OpenWrt. Ghi rõ kernel, DTB, phần cứng thay thế và mọi bước không đi qua web gốc.
- [ ] Thử đường nâng cấp web OEM trong VM khi có đầy đủ dịch vụ và phiên quản trị hợp lệ. Theo dõi lỗi qua từng bước tải lên, xác thực, ghi và khởi động lại.

Kết quả của máy ảo chỉ dùng cho giai đoạn thử nghiệm. Giữ dump và thông tin riêng ngoài GitHub. Không đưa factory hoặc sysupgrade vào gói thử nghiệm.

## Tiêu chí nghiệm thu

- [ ] **Build tái lập.** Ghim mã nguồn, patch, cấu hình, toolchain và phụ thuộc. Build sạch hai lần, đối chiếu SHA-256 hoặc giải trình từng sai khác. Lưu log và manifest. Báo cáo trước chỉ làm sạch một số thành phần. [Hash CI và hash cục bộ khác nhau](docs/RAM-validation.md).
- [ ] **Khởi động thử.** Xác nhận phạm vi RAM, vùng dự trữ, console, SMP và watchdog trên H196A V9. Boot initramfs đến shell, thu log và xác nhận máy vẫn trở lại stock sau khi tắt nguồn.
- [ ] **Lưu trữ và phục hồi.** Đối chiếu NAND ID, ECC, bad block, sơ đồ MTD, cơ chế chọn firmware và dữ liệu riêng từng máy. Kiểm tra bản sao lưu và thực hành phục hồi trên máy thử. Bảo toàn bootloader, MAC và hiệu chuẩn RF.
- [ ] **Cài từ web ZTE.** Ghi nhận đường cập nhật hợp lệ của stock, các yêu cầu về định dạng, model và xác thực. Dùng đúng file factory ứng viên trên trang web stock của bo thật. Ghi lại kết quả nhận file, cập nhật, reboot, LAN và đăng nhập LuCI. Kiểm tra xử lý file lỗi và sai model trong môi trường cô lập, trước mọi thao tác ghi.
- [ ] **Mạng và giao diện.** Kiểm tra từng jack WAN/LAN, VLAN, DHCP, DNS, IPv4/IPv6, PPPoE, NAT, firewall, bridge/AP, LuCI, SSH, LED, nút và khôi phục mặc định. Ghi tốc độ hai chiều, mất gói, tải CPU và RAM.
- [ ] **Wi-Fi.** Xác minh PCI ID, calibration và địa chỉ MAC của từng radio. Thử AP 2,4 GHz và 5 GHz riêng rồi đồng thời, kiểm tra bảo mật, kênh hợp lệ, kết nối lại và truyền dữ liệu hai chiều.
- [ ] **Độ ổn định.** Chạy tải hỗn hợp LAN, WAN và hai radio liên tục ít nhất 24 giờ. Thử 10 lần bật nguồn từ trạng thái tắt và 10 lần reboot. Lưu log lỗi, bộ nhớ, nhiệt độ nếu có cảm biến và mọi lần mất kết nối. Điều tra mọi lần treo, mất radio, hỏng dữ liệu hoặc reboot ngoài dự kiến.
- [ ] **Nâng cấp.** Thử sysupgrade có giữ và xóa cấu hình, kiểm tra tính bền vững của overlay, quay lại stock rồi cài lại. Xác nhận MAC và dữ liệu hiệu chuẩn sau mỗi vòng.
- [ ] **Phát hành.** Gắn mỗi kết quả với commit, SHA-256 của image, phần cứng, điều kiện thử, lệnh hoặc thao tác, log và kết quả kỳ vọng/thực tế. Công bố file factory và sysupgrade đúng bản đã thử, checksum, hướng dẫn cài, phục hồi và giới hạn đã biết sau khi mọi tiêu chí kỹ thuật đạt.

## Quy tắc bằng chứng

Tách kết quả kiểm tra tĩnh, build CI, mô phỏng và chạy trên bo. Khi có thể, chạy thành phần firmware gốc trong môi trường ảo cô lập, dùng bộ nhớ và thiết bị lưu trữ giả để quan sát hành vi cập nhật. Ghi rõ thành phần nào được giả lập và giới hạn. Kết quả boot RAM, QEMU hoặc CI chỉ xác nhận phần đã thử. Bằng chứng cài web cần bao gồm toàn bộ quá trình trên bo H196A V9 thật.

Trạng thái mỗi ca thử gồm **chưa chạy**, **bị chặn**, **đạt** hoặc **lỗi**. Giữ bản thử tách khỏi mục Releases. Loại bỏ mật khẩu, thông tin thuê bao, MAC, serial và dữ liệu hiệu chuẩn riêng khỏi bằng chứng công khai.
