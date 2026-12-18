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

# Use a separate DTB for RAM testing, even on a device with OpenWrt installed.
define Build/append-h196a-ram-dtb
	cat $(KDIR)/image-$(word 2,$(DEVICE_DTS)).dtb >> $@
endef

# Candidate load address only. Reserved RAM and relocation still need UART evidence.
define Build/uImage-ramboot-128m
	$(if $(UIMAGE_TIME),SOURCE_DATE_EPOCH="$(UIMAGE_TIME)") \
	mkimage -A $(LINUX_KARCH) -O linux -T kernel -C none \
		-a 0x44008000 -e 0x44008000 \
		-n '$(call toupper,$(LINUX_KARCH)) $(VERSION_DIST) Linux-$(LINUX_VERSION)' \
		-d $@ $@.new
	mv $@.new $@
endef

# Lab image only. Stock web acceptance and boot are unverified.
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
  DEVICE_DTS := zx279128s-zte-zxhn-h196a-v9 zx279128s-zte-zxhn-h196a-v9-ram
  KERNEL_LOADADDR := 0x40008000
  KERNEL_ENTRY := 0x40008000
  KERNEL_NAME := zImage
  KERNEL_SIZE := 4096k
  KERNEL := kernel-bin | append-dtb | uImage none | zte-slot-marker | check-size $$(KERNEL_SIZE)
  KERNEL_INITRAMFS := kernel-bin | append-h196a-ram-dtb | uImage-ramboot-128m
  KERNEL_INITRAMFS_SUFFIX := .uImage
  BLOCKSIZE := 128k
  PAGESIZE := 2048
  DEVICE_PACKAGES := kmod-mt7603 kmod-mt7615e kmod-mt7663-firmware-ap \
	-wpad-basic-mbedtls wpad-mesh-mbedtls kmod-batman-adv batctl-default \
	luci mtd nand-utils ubi-utils
  IMAGES := sysupgrade.bin factory.bin
  IMAGE/sysupgrade.bin := sysupgrade-tar | append-metadata
  IMAGE/factory.bin := zte-h196a-factory
endef
TARGET_DEVICES += zte_zxhn-h196a-v9

$(eval $(call BuildImage))
