# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/image.mk

# cspboot requires the 32-byte ZTE slot marker before the legacy uImage.
define Build/zte-slot-marker
	( printf '\063\063\063\063\314\314\314\314\210\210\210\210\335\335\335\335'; \
	  printf '\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377'; \
	  cat $@ ) > $@.new
	mv $@.new $@
endef

# RAM-only TFTP initramfs uImage for 128 MiB H196A V9:
# Loads at 0x44008000 (inside [0x40000000, 0x48000000) and above U-Boot's
# 0x41000000..0x41ffffff Ethernet DMA buffers).
define Build/uImage-ramboot-128m
	$(if $(UIMAGE_TIME),SOURCE_DATE_EPOCH="$(UIMAGE_TIME)") \
	mkimage -A $(LINUX_KARCH) -O linux -T kernel -C none \
		-a 0x44008000 -e 0x44008000 \
		-n '$(call toupper,$(LINUX_KARCH)) $(VERSION_DIST) Linux-$(LINUX_VERSION)' \
		-d $@ $@.new
	mv $@.new $@
endef

# Package kernel + SquashFS into stock-web-flashable ZTE H196A V9 factory.bin
# (signlen=0, version=V9.0.0C9_OWRT > V9.0.0C8_VN1, key1=0x266, key2=0x1).
define Build/zte-h196a-factory
	python3 $(CURDIR)/../scripts/mkfactory-h196a.py \
		--kernel $(IMAGE_KERNEL) \
		--rootfs $(IMAGE_ROOTFS) \
		--out $@.new
	mv $@.new $@
endef

define Device/zte_zxhn-h196a-v9
  DEVICE_VENDOR := ZTE
  DEVICE_MODEL := ZXHN H196A
  DEVICE_VARIANT := V9
  DEVICE_DTS_DIR := ../dts
  DEVICE_DTS := zx279128s-zte-zxhn-h196a-v9
  KERNEL_LOADADDR := 0x40008000
  KERNEL_ENTRY := 0x40008000
  KERNEL_NAME := zImage
  KERNEL_SIZE := 4096k
  KERNEL := kernel-bin | append-dtb | uImage none | zte-slot-marker | check-size $$(KERNEL_SIZE)
  KERNEL_INITRAMFS := kernel-bin | append-dtb | uImage-ramboot-128m
  KERNEL_INITRAMFS_SUFFIX := .uImage
  BLOCKSIZE := 128k
  PAGESIZE := 2048
  DEVICE_PACKAGES := kmod-mt7603 kmod-mt7615e kmod-mt7663-firmware-ap \
	wpad-basic-mbedtls luci mtd nand-utils
  IMAGES := sysupgrade.bin factory.bin
  IMAGE/sysupgrade.bin := sysupgrade-tar | append-metadata
  IMAGE/factory.bin := zte-h196a-factory
endef
TARGET_DEVICES += zte_zxhn-h196a-v9

$(eval $(call BuildImage))
