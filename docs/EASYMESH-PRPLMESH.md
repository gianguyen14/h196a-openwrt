# EasyMesh (`prplMesh 6.0.1`) — ZTE ZXHN H196A V9 (OpenWrt) ↔ Google WiFi (OpenWrt)

> **Trạng thái hiện tại (2026-12-19):**
> - **Phase 0 (GATE M0 — PoC backhaul không dây 5 GHz trên `mac80211_hwsim`):** **PASS 100%** (WPS-PBC Multi-AP, 4-addr WDS bridge, IEEE 1905.1 discovery, `bml_conn_map` Active, client DHCP + ping + `iperf3` **201 / 198 Mbps**, đo PSS RAM thực tế).
> - **Phase 1 (M1 — Cross-compile H196A `arm_cortex-a9_musl_eabi` soft-float, Linux 6.18):** **PASS** (20/20 ELF thuần ARMv7 soft-float, smoke-test + unit-test `phyX-apY`/`phy1-sta0` chạy trực tiếp trên `qemu-arm`, đóng gói `.apk` riêng cho `prplmesh-agent` + phụ thuộc).
> - **Phase 2 & 3 (M2–M3 — Onboard & đo thực tế trên bo H196A + Google WiFi):** **Chờ chạy trên phần cứng thật** (mọi số liệu throughput / roaming / ổn định dài hạn trên MT7663 ↔ QCA4019 chỉ chốt sau khi đo trên 2 bo thật).

---

## 1. Kiến trúc mục tiêu (backhaul 5 GHz không dây)

```text
Internet ── Google WiFi (OpenWrt, ipq40xx / QCA4019)           ZTE H196A V9 (OpenWrt, sanechips / MT7663 + MT7603E)
            prplMesh CONTROLLER + AGENT (Gateway)   ))) 5GHz )))   prplMesh AGENT (WDS-Repeater, dumb AP)
            BackhaulBSS + FronthaulBSS (multi_ap=3)   bSTA WPS     phy1-sta0 (multi_ap=1) + phy1-ap0 / phy0-ap0
            WAN / DHCP / DNS / Firewall                            br-lan (proto dhcp), tắt dnsmasq/odhcpd/firewall
```

---

## 2. Kết quả Phase 0 (GATE M0 — PoC không dây trên `mac80211_hwsim`)

Trước khi port sang H196A, toàn bộ luồng wireless backhaul của `prplMesh 6.0.1` (NL80211 BWL, không Ambiorix/WHM) đã được dựng trên 3 network namespace Linux (`gw`, `ag`, `cli`) với 3 radio ảo `mac80211_hwsim`:

| Lớp kiểm chứng | Kết quả thực đo |
|---|---|
| **Lớp 1 — WPS-PBC Multi-AP** | `hostapd` (`multi_ap=3`, `wds_sta=1`, ch 36) ↔ `wpa_cli wps_pbc multi_ap=1`: nhận `WPS-CRED-RECEIVED` → `WPS-SUCCESS`, tự ghi `multi_ap_backhaul_sta=1` → `WPA COMPLETED` trong **12 giây**. |
| **Lớp 2 — Bridge 4-addr WDS** | GW `br-lan` gồm `wlan0` + `wlan0.sta1`; Agent `br-lan` gồm `wlan1` (4-addr bSTA) + `wlan0` (Fronthaul AP). |
| **Lớp 3 — IEEE 1905.1 qua WDS** | `transport.log` ghi nhận `Adding new neighbor with AL MAC 02:00:00:00:03:00`, chạy `capability_reporting_task` và `channel_selection_task`. |
| **Lớp 4 — Controller Topology** | `beerocks_cli -c bml_conn_map` báo **cả hai** node `Active`: `GW_BRIDGE` (`GW_MASTER`, `10.99.0.1`) và `IRE_BRIDGE` không dây (`Prpl_02:00`, `AL-MAC: 02:00:00:00:02:00`, `10.99.0.2`, `RADIO: wlan0 ch: 36`). |
| **Lớp 5 — Data (DHCP + Ping)** | Client STA nối vào Fronthaul AP của Agent nhận DHCP từ GW (`yiaddr=10.99.0.183`, server `10.99.0.1`); `ping 10.99.0.1` 4/4, **0% loss**, RTT `0.14 ms`. |
| **Lớp 6 — Throughput (`iperf3`)** | **201 Mbits/sec** sender / **198 Mbits/sec** receiver, **0 retries** (truyền 120 MiB trong 5 giây qua backhaul không dây). |
| **RAM thực đo (PSS `smaps_rollup`, x86_64)** | `ieee1905_transport`: **2.1 MiB** · `beerocks_agent`: **6.4 MiB** · `beerocks_fronthaul`: **4.1 MiB/radio** → tổng Agent 1–2 radio ≈ **12.6–16.6 MiB** trên x86_64 (~10–14 MiB trên ARM 32-bit, vừa trong 128 MiB RAM của H196A). |

---

## 3. Kết quả Phase 1 (M1 — Gói `.apk` H196A ARM soft-float)

Công thức đóng gói nằm tại [`package/prplmesh-stock/`](../package/prplmesh-stock/) và script build tái lập [`scripts/build-prplmesh-apks.sh`](../scripts/build-prplmesh-apks.sh). Ảnh firmware nền H196A (`factory.bin` / `sysupgrade.bin`) **không bị phình**; các gói `.apk` cài rời lên `/overlay` UBIFS 15.6 MiB (có nén LZO).

### Các patch áp dụng trên `prplMesh 6.0.1`
1. **`100-stock-platform.patch`** — dựa trên `krotname/openwrt-prplmesh-easymesh @ 5ae4175`, đồng thời:
   - Chuyển DHCP backend sang **`dhcp/luci_rpc`** (theo báo cáo `ikm-san/ln6001-lab#1`, thay cho `dhcp/uci`).
   - Sửa lỗi wireless backhaul: không ghi đè `bridge_iface=br-lan` khi `backhaul_wire_iface='none'`.
2. **`110-stock-wifi-hardening.patch`** — kiểm tra và bảo vệ cấu hình Wi-Fi UCI (`krotname`).
3. **`120-standalone-controller-bml.patch`** — cho phép `beerocks_cli`/BML hoạt động không cần Ambiorix (`krotname`).
4. **`130-honor-channel-task-flags.patch`** — vá `controller/src/beerocks/master/db/db.h` để `db()` thực sự tôn trọng `channel_select_task_enabled='0'` và `dfs_task_enabled='0'` (ngăn controller tự đổi sang kênh DFS và treo CAC).
5. **`140-openwrt-iface-names-and-hal-fixes.patch`** — thêm tiền tố `"phy"` vào `ifname_prefix_list[]`, phân giải tên interface OpenWrt (`phy0-ap0`, `phy1-ap0`, `phy1-sta0`, `phy1-ap0.1`, `wl0.0-ap0`), sửa `get_iface_string_from_iface_vap_ids()` trả `<iface>.<vap_id>` thay vì chuỗi rỗng, và chỉ fallback `get_ids_from_iface_string()` khi `get_vap_id_with_bss()` trả `< 0`.
6. **`files/610-hostapd_cli_ujail_permission.patch`** — áp lên `wpa_ctrl.c` (SHA-256 kiểm chứng trước/sau) để `prplmesh` giao tiếp được với socket `hostapd`/`wpa_supplicant` chạy dưới `ujail` (`network:network`).
7. **`files/prplmesh.init`** — hỗ trợ `option mandatory_interfaces` từ UCI (thay cho hardcode `wl0-ap0`/`wl1-ap0`) và giới hạn log mặc định `log_global_size=200000` (200 KB) để chống tràn tmpfs trên máy 128 MiB RAM.

### Kiểm chứng nhị phân ARM (`arm_cortex-a9_musl_eabi`)
- **Soft-float ABI audit:** 20/20 ELF (`Flags: 0x5000200, Version5 EABI, soft-float ABI`, `Tag_CPU_name: "7-A"`, **không** lẫn VFP/hard-float).
- **Reproducibility audit:** 2 lượt clean-build độc lập ra **đúng 1 SHA-256 bit-for-bit** cho cả `prplmesh-agent-6.0.1-r5.apk` và `prplmesh-stock-6.0.1-r5.apk` (`PRPLMESH_APK_REPRODUCIBLE: PASS`).
- **Path leak audit:** 0 đường dẫn tuyệt đối của máy build trong các nhị phân đã strip.
- **QEMU-ARM (`qemu-arm`) smoke test:** cả 5 nhị phân (`ieee1905_transport`, `beerocks_agent`, `beerocks_fronthaul`, `beerocks_controller`, `beerocks_cli`) khởi chạy sạch với thư viện `musl` của rootfs H196A.
- **QEMU-ARM unit test trên `libbcl.so.6` đã strip:** `phy0-ap0` → `id=0,vap=0`, `phy1-ap0` → `id=1,vap=0`, `phy1-sta0` → `id=1,vap=0`, `phy1-ap0.1` → `id=1,vap=1`, `wl0.0-ap0` → `id=0,vap=0`, `get_iface(phy1-ap0,1)` → `phy1-ap0.1` (**PASS**).
- **Dung lượng trên H196A:** `prplmesh-agent-6.0.1-r5.apk` (3.4 MiB) + 7 gói phụ thuộc (`libstdcpp6`, `libopenssl3`, `libnl-*`, `hostapd-utils`, `wpa-cli`) tổng **~6.1 MiB** nén; vừa vặn trong 15.6 MiB `/overlay` UBIFS (H196A nền đã tích hợp sẵn `wpad-mesh-mbedtls` có WPS + Multi-AP + WDS + 802.11k/v, `libuci`, `libubus`, `libubox`, `libjson-c5`).

### Danh sách `.apk` & SHA-256 (`arm_cortex-a9`, Linux 6.18)

Toàn bộ gói trên GitHub Release `openwrt-antigravity` đã được **ký số bằng ECDSA P-256** (`apk adbsign` + chỉ mục `packages.adb` đã ký) và kiểm chứng cài đặt trực tiếp bằng binary `apk` ARM thật dưới `qemu-arm` trên rootfs H196A **không cần `--allow-untrusted` hay `--force-non-repository`**. Khóa công khai [`h196a-openwrt.pem`](../target/base-files/etc/apk/keys/h196a-openwrt.pem) cũng đi kèm trong gói nén và đã tích hợp sẵn vào `target/base-files/etc/apk/keys/` cho các bản build firmware sau.

| File trong gói Release (đã ký ECDSA P-256) | Dung lượng | SHA-256 (bản đã ký trên Release) | SHA-256 (build không ký tái lập) |
|---|---:|---|---|
| `prplmesh-agent-6.0.1-r5.apk` *(khuyên dùng cho H196A)* | 3.4 MiB | `d6d0ed05d8a957b9c645788c6e88ea634924bb750caf64f2292c049a7b81f92f` | `46459c34af68dc3d8902f1ca1b8375150cca115741191b500e475d23a9d2cf2f` |
| `prplmesh-stock-6.0.1-r5.apk` *(Controller+Agent, tùy chọn)* | 4.7 MiB | `edb29990caf4a452b903e2ffe18c10b4d3cfff048886373eb3bf71e7a46195da` | `bcf084a889ba3d6bf8e2deab84c810300db19b4dcd37def9066fe10c78807b77` |
| `libstdcpp6-15.3.0-r5.apk` | 594 KiB | `8e8b7a87675cb2be0cc9aa3cd677d739a3181e8c9f080d58e60184b604e0f77d` | `5c4be351ccd1ab52b4b039fc0bc9b74bdaafd8f35b5e1a9c7904fab85153873b` |
| `libopenssl3-3.5.9-r2.apk` | 1.8 MiB | `f6b27dc4bedd6ab2ed6f65db14df89dc24d8a9c96f5bb88260e5d75f313e0f5c` | `d088dcdf28d1ee940988afe4499477e492c41cca2058680ae5262f2547c5b793` |
| `libnl-core200-3.12.0-r2.apk` | 37 KiB | `96f2ef645b53aa3c709bc7bb617ea995dd08521a49ba51d73656a48a590ad4c6` | `9c74c72807707ad692084b54c01f49f49edf42129e82ea9be5408e3300a00d30` |
| `libnl-genl200-3.12.0-r2.apk` | 7.3 KiB | `870d8db49d7556f253640eba897dda079d4963b68b1e9d886a8dd42996c69fb7` | `9cce4f12d5de58697b063f182e8577d7a32de9cdcad6c5c6e560d70453c1f3ba` |
| `libnl-route200-3.12.0-r2.apk` | 172 KiB | `b42b4f3629da143194200a62174a4a7a6b929249bb4bc7120904e933777d92b7` | `be5925f664dc14762e453cbb2b915c396c8095f39240807120a3b97c6b7a41d4` |
| `hostapd-utils-2026.12.03~96e58eab-r4.apk` | 20 KiB | `4069a57eb948963a2ad43114cd070351bc19d0237b5859ffa9d2432588b9aa8e` | `7b5cc0baa921d84a86f4dadc9f7d6b729e450a797b6a1a0c2b940d3cfda9436d` |
| `wpa-cli-2026.12.03~96e58eab-r4.apk` | 34 KiB | `b20b0847ebe363546e9c146df762161b3a57e1906711f2b05701a82fecc3e8fb` | `d94e0a733aee4ef4b5e501816e0373a8db2d6a19a37983199e629612cdf7d632` |
| `packages.adb` *(chỉ mục repo đã ký)* | 3.6 KiB | `c5841015cfe53baada3fa3015e224898fbf35e1e223cfc5a4c82abded2dad091` | — |
| `h196a-openwrt.pem` *(khóa công khai ECDSA P-256)* | 178 B | `305a5b4ebd7007c4cae1ca1d6892f6fcc033c7d7b77c160ec408ce8dd6ea143d` | — |
| `h196a-prplmesh-6.0.1-r5-arm_cortex-a9-apks.tar.gz` *(gói tổng hợp trên Release)* | 11 MiB | `6844a9340302b101f85b3b20ca006808aedf3018168d59d19edb5bf81b882ce6` | — |

### Cách tự build lại để đối chiếu (reproducible)

```bash
bash scripts/prepare-h196a.sh /tmp/h196a-tree
# (Nếu chưa build toolchain/libs trước đó, chạy `make tools/install toolchain/install` trước)
bash scripts/build-prplmesh-apks.sh /tmp/h196a-tree /tmp/h196a-prplmesh-apks
```

---

## 4. Phase 2 — Cài đặt & Cấu hình trên 2 bo thật

> ⚠️ **Lưu ý quan trọng cho Google WiFi (`ipq40xx`, OpenWrt 25.12.6):**
> - Trước khi đổi `wpad`, giữ kết nối **dây LAN** vào Google WiFi để không mất quản trị khi khởi động lại Wi-Fi.
> - Thay `ath10k-firmware-qca4019-ct` bằng **`ath10k-firmware-qca4019`** (mainline) và dùng `wpad-mbedtls` / `wpad-mesh-mbedtls` đầy đủ có WPS + Multi-AP (`hostapd -vwps` phải thoát 0).
> - Khi chạy Google WiFi ở chế độ **Gateway (`Multi-AP-Controller-and-Agent`)**, gói `prplmesh-stock` trên Google WiFi cũng **cần** các bản vá trong [`package/prplmesh-stock/patches/`](../package/prplmesh-stock/patches/) (`130-honor-channel-task-flags`, `140-openwrt-iface-names-and-hal-fixes`, `dhcp/luci_rpc`, và fix `backhaul_wire_iface != "none"`). Nếu đang dùng bản cũ `r4` chỉ hỗ trợ `Controller-only`, nên build lại `prplmesh-stock` `r5` bằng SDK `ipq40xx` 25.12.6 cùng bộ patch này.

### 4.1 Cài đặt trên H196A V9 (OpenWrt)

1. Kiểm tra bản nền H196A đang chạy bản UBIFS mới nhất (`283122b`, `/overlay` là `ubifs` ~15.6 MiB, `h196a-trial-keep` đã chạy thành công, và 5 GHz đã đạt công suất thật ~18–20 dBm).
2. Tải gói `h196a-prplmesh-6.0.1-r5-arm_cortex-a9-apks.tar.gz` từ GitHub Release `openwrt-antigravity`, giải nén vào `/tmp/` trên H196A và cài **không cần cờ `--allow-untrusted`**:

```sh
cd /tmp/h196a-prplmesh-6.0.1-r5
sha256sum -c sha256sums.txt
cp h196a-openwrt.pem /etc/apk/keys/
apk add --no-network -X ./packages.adb prplmesh-agent hostapd-utils wpa-cli
```
*(Lệnh `cp h196a-openwrt.pem /etc/apk/keys/` chỉ cần làm 1 lần trên các máy đã flash firmware trước commit chứa khóa công khai; từ các bản firmware build sau, khóa đã có sẵn trong `/etc/apk/keys/`.)*

Kiểm tra nhanh sau cài:
```sh
df -h /overlay
uci get prplmesh.config.enabled   # phải là 0 (mặc định tắt an toàn)
```

### 4.2 Cấu hình Google WiFi (Router chính — Controller + Agent, `Gateway`)

Xác định đúng radio 5 GHz bằng `iw dev` (giả sử `radio1` = 5 GHz, iface AP là `phy1-ap0`; thay đúng tên máy bạn nếu ngược). Chọn **kênh 5 GHz cố định non-DFS** (ví dụ `36` hoặc `149`, cùng `country 'VN'`).

**`/etc/config/wireless` (phần 5 GHz trên Google WiFi):**
```uci
config wifi-device 'radio1'
	option band '5g'
	option channel '36'
	option htmode 'VHT80'
	option country 'VN'
	option disabled '0'

config wifi-iface 'default_radio1'
	option device 'radio1'
	option network 'lan'
	option mode 'ap'
	option ssid 'TEN_WIFI_NHA'
	option encryption 'psk2+ccmp'
	option key 'MAT_KHAU_MANH'
	option multi_ap '3'
	option wds '1'
	option wps_pushbutton '1'
	option ieee80211k '1'
	option ieee80211v '1'
	option bss_transition '1'
```

**`/etc/config/prplmesh` (trên Google WiFi — Gateway):**
```uci
config prplmesh 'config'
	option enabled '1'
	option enable '1'
	option management_mode 'Multi-AP-Controller-and-Agent'
	option operating_mode 'Gateway'
	option master '1'
	option gateway '1'
	option wired_backhaul '0'
	option backhaul_wire_iface 'none'
	option backhaul_band '5GHz'
	option mandatory_interfaces 'phy1-ap0'
	option ssid 'TEN_WIFI_NHA'
	option mode_enabled 'WPA2-Personal'
	option key_passphrase 'MAT_KHAU_MANH'
	option channel_select_task_enabled '0'
	option dfs_task_enabled '0'
	option dfs_reentry '0'
	option band_steering '1'
	option client_11k_roaming '1'
	option client_roaming '1'
	option use_explicit_bss_profiles '1'

config wifi-device 'radio1'
	option hostap_iface 'phy1-ap0'
	option wireless_section 'default_radio1'
	option wireless_device 'radio1'
	option hostap_iface_steer_vaps 'phy1-ap0'
	option dcs_enable '0'
```

### 4.3 Cấu hình H196A V9 (Node phụ — Agent `WDS-Repeater`, Dumb AP)

1. Biến H196A thành **Dumb AP** (`lan` lấy IP DHCP từ Google WiFi qua backhaul, tắt `dnsmasq`/`odhcpd`/`firewall`, bỏ `wan`):
```sh
uci set network.lan.proto='dhcp'
uci -q delete network.lan.ipaddr
uci -q delete network.lan.netmask
uci -q delete network.wan
uci -q delete network.wan6
uci commit network

/etc/init.d/dnsmasq disable; /etc/init.d/dnsmasq stop
/etc/init.d/odhcpd disable; /etc/init.d/odhcpd stop
/etc/init.d/firewall disable; /etc/init.d/firewall stop
```
*(Gợi ý: giữ tạm 1 IP alias hoặc static lease trên Google WiFi cho MAC `br-lan` của H196A để dễ SSH về sau.)*

2. **`/etc/config/wireless` trên H196A** (`radio0` = MT7603E 2.4 GHz, `radio1` = MT7663 5 GHz — xác nhận lại bằng `iwinfo`):
```uci
config wifi-device 'radio0'
	option band '2g'
	option channel 'auto'
	option htmode 'HT20'
	option country 'VN'
	option disabled '0'

config wifi-iface 'default_radio0'
	option device 'radio0'
	option network 'lan'
	option mode 'ap'
	option ssid 'TEN_WIFI_NHA'
	option encryption 'psk2+ccmp'
	option key 'MAT_KHAU_MANH'
	option multi_ap '3'
	option wds '1'
	option ieee80211k '1'
	option ieee80211v '1'
	option bss_transition '1'

config wifi-device 'radio1'
	option band '5g'
	option channel '36'
	option htmode 'VHT80'
	option country 'VN'
	option disabled '0'

config wifi-iface 'default_radio1'
	option device 'radio1'
	option network 'lan'
	option mode 'ap'
	option ssid 'TEN_WIFI_NHA'
	option encryption 'psk2+ccmp'
	option key 'MAT_KHAU_MANH'
	option multi_ap '3'
	option wds '1'
	option ieee80211k '1'
	option ieee80211v '1'
	option bss_transition '1'

# Backhaul STA 5 GHz nối về Google WiFi (4-addr WDS Multi-AP)
config wifi-iface 'bsta_radio1'
	option device 'radio1'
	option network 'lan'
	option mode 'sta'
	option ifname 'phy1-sta0'
	option ssid 'TEN_WIFI_NHA'
	option encryption 'psk2+ccmp'
	option key 'MAT_KHAU_MANH'
	option multi_ap '1'
	option wds '1'
	option wps '1'
```

3. **`/etc/config/prplmesh` trên H196A** (chỉnh các trường sau từ file mẫu mặc định):
```sh
uci set prplmesh.config.enabled='1'
uci set prplmesh.config.enable='1'
uci set prplmesh.config.management_mode='Multi-AP-Agent'
uci set prplmesh.config.operating_mode='WDS-Repeater'
uci set prplmesh.config.wired_backhaul='0'
uci set prplmesh.config.backhaul_wire_iface='none'
uci set prplmesh.config.ssid='TEN_WIFI_NHA'
uci set prplmesh.config.key_passphrase='MAT_KHAU_MANH'
uci set prplmesh.radio1.sta_iface='phy1-sta0'
uci commit prplmesh
```

---

## 5. Phase 3 — Ghép WPS-PBC & Checklist kiểm chứng 7 lớp trên phần cứng thật

1. Khởi động lại mạng và `prplmesh` trên **Google WiFi trước**, sau đó trên **H196A**:
```sh
wifi reload && /etc/init.d/prplmesh enable && /etc/init.d/prplmesh restart
```
2. Kích ghép **WPS-PBC** (chạy lệnh 1 trên Google WiFi, trong vòng 2 phút chạy lệnh 2 trên H196A):
```sh
# Trên Google WiFi (Controller):
hostapd_cli -p /var/run/hostapd -i phy1-ap0 wps_pbc

# Trên H196A (Agent):
wpa_cli -p /var/run/wpa_supplicant -i phy1-sta0 wps_pbc multi_ap=1
```

3. **Kiểm chứng đủ 7 lớp** (chỉ coi là thành công khi qua hết 7 lớp):

| Lớp | Lệnh kiểm chứng | Tiêu chí PASS |
|---|---|---|
| **1. Wi-Fi / Multi-AP** | `iw dev phy1-sta0 link` (H196A) & `iw dev phy1-ap0 station dump` (GW) | Kết nối 5 GHz, hiện cờ 4-addr / `WDS`. |
| **2. Bridge 4-addr** | `ls /sys/class/net/br-lan/brif` (cả 2 cục) | GW có `phy1-ap0.sta*`, H196A có `phy1-sta0`, `phy1-ap0`, `phy0-ap0`. |
| **3. IEEE 1905.1** | `ls -lh /tmp/beerocks/logs/` & `grep -i neighbor /tmp/beerocks/logs/*transport*` | Thấy neighbor AL-MAC của H196A trên GW và ngược lại. |
| **4. Topology** | `/opt/prplmesh/bin/beerocks_cli -c bml_conn_map` (trên GW) | Hiện cả `GW_BRIDGE` và `IRE_BRIDGE` (H196A) đều `Status: Active`. |
| **5. Data + Internet** | Điện thoại nối SSID trên H196A (không dây LAN giữa 2 cục) | Nhận IP DHCP từ Google WiFi, ra Internet bình thường. |
| **6. Hiệu năng & RAM** | `iperf3` qua backhaul không dây + `free -m` trên H196A | Throughput ổn định, RAM trống (available) trên H196A còn thoải mái, không OOM. |
| **7. Ổn định** | Reboot H196A + reboot Google WiFi | Tự kết nối lại backhaul 5 GHz và tái xuất hiện `Active` trong `bml_conn_map`. |
