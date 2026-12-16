# Chạy thử H196A V9 bằng QEMU

[Báo cáo](../docs/VM-lab-2026-12-16.md) · [Kết quả](../docs/vm-lab-results.json)

Dùng Linux x86-64 với tài khoản thường trong môi trường cô lập. Các VM chạy không có NIC. Đặt dữ liệu riêng, thư mục tạm và thư mục build ngoài Git. Chỉ dùng đầu vào tin cậy. Dump, ảnh RAM và log đầy đủ có thể chứa thông tin riêng. Không gắn thiết bị lưu trữ vật lý.

## Hai chương trình QEMU

Cần QEMU của hệ thống trên PATH cho máy ARM `virt` chạy Linux nandsim và một bản QEMU xây riêng cho `h196a-lab`. Không thay chương trình trên PATH bằng bản tối giản này.

Dùng mã nguồn Debian `qemu_10.0.13+ds.orig.tar.xz` có SHA-256 `6a0888e806c2ffc0c5f0733e974f9aea55491950d3c47c98669c8b236dde59ae`. Chạy từ thư mục gốc repo. Script sửa bản giải nén riêng. Cần GCC, make, pkg-config, Ninja, Python 3, venv, Meson, pycotap, GLib, pixman, libfdt và zlib kèm các gói phát triển. Để chạy thử cần thêm cpio, device-tree-compiler, qemu-utils và qemu-system-arm.

```sh
set -eu
umask 077
lab="$HOME/h196a-private"
mkdir -p "$lab/src" "$lab/guest" "$lab/tmp"
export TMPDIR="$lab/tmp"
tar -xJf "$lab/qemu_10.0.13+ds.orig.tar.xz" --strip-components=1 -C "$lab/src"
bash vm/build.sh "$lab/src" "$lab/build"
board="$lab/build/qemu-system-arm"
python3 vm/test_lab.py
sh scripts/test-upgrade-guards.sh
```

Trong lần đo, QEMU dùng thêm đường dẫn header và thư viện riêng của môi trường build. Bản tùy chỉnh dùng cấu hình `arm-softmmu` trong [build.sh](build.sh). Không cần thay kernel hoặc DTB của OpenWrt.

## Dữ liệu đầu vào

Giải nén đúng bốn gói Debian armhf dưới đây vào cùng thư mục trống. Không cài lên host. Cần đúng một kernel armmp và các module tương ứng ở dạng `.ko.xz`.

| Gói | Phiên bản đã dùng |
|---|---|
| busybox-static | 1:1.37.0-6+b9 |
| libc6 | 2.41-12+deb13u5 |
| mtd-utils | 1:2.3.0-1 |
| linux-image-6.12.117+deb13-armmp | 6.12.117-1 |

```sh
for package in "$lab"/armhf/*.deb; do
    dpkg-deb -x "$package" "$lab/guest"
done
```

Dùng dump BIN vùng dữ liệu chính 128 MiB hoặc ZIP chứa các BIN đó. Trong ví dụ, `c18.zip` chứa một dump và `others.zip` chứa bốn dump. `c8.bin` là gói cập nhật C8_VN1 gốc. Đổi tên đường dẫn tùy nơi lưu.

Giải nén artifact QEMU-ONLY tin cậy vào `$lab/parts`. Đối chiếu SHA-256 từng thành phần với log CI độc lập. Nếu gói hết hạn, dùng đầu ra đã qua `scripts/check-full.py` trong một checkout đúng phiên bản build rồi chạy lệnh dưới đây từ checkout đó. Ghi riêng hash mới nếu build khác. Không gán kết quả cũ cho image mới.

```sh
GITHUB_SHA="$(git rev-parse HEAD)" bash scripts/stage-vm.sh \
    "$lab/openwrt/bin/targets/sanechips/generic" "$lab/parts"
```

## Chạy lại từ checkout chứa vm/

```sh
python3 vm/stock.py --qemu "$board" "$lab/c18.zip" "$lab/others.zip"
python3 vm/stock.py --qemu "$board" --c8 "$lab/c8.bin" "$lab/c18.zip"
python3 vm/flashlab.py --qemu "$board" --guest "$lab/guest" \
    --components "$lab/parts" "$lab/c18.zip" "$lab/others.zip"
python3 vm/flashlab.py --negative-only --qemu "$board" --guest "$lab/guest" \
    --components "$lab/parts" "$lab/c18.zip"
```

- `stock.py` xuất tên tiến trình đã chọn ở giây 45 và 85 theo đồng hồ host. Giá trị `null` nghĩa là không xác định được danh sách. Lệnh này không gửi HTTP. Phép đo HTTP ZTE trong báo cáo dùng phiên chẩn đoán riêng.
- `flashlab.py` so sánh NAND trước và sau ghi, rồi chạy hai tiến trình QEMU nối tiếp. Đầu ra chuẩn mỗi lượt là một dòng JSON. Kiểm tra mã thoát của toàn bộ lệnh. Tùy chọn `--once` bỏ qua kiểm tra dữ liệu tồn tại qua lần khởi động thứ hai.
- `--negative-only` chỉ chạy ca đối chứng. Sau khi đối chiếu bản ghi, chương trình lật một bit trên bản sao RAM của SquashFS. Ca này chỉ đạt khi có đúng lỗi VFS dự kiến trước procd.
- Thư mục tạm bị xóa khi kết thúc. Nếu cần lưu kết quả, chuyển hướng đầu ra chuẩn vào tệp riêng. Kiểm tra nội dung trước khi chia sẻ.
