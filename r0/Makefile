# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/image.mk

define Device/zte_zxhn-h196a-v9
  DEVICE_VENDOR := ZTE
  DEVICE_MODEL := ZXHN H196A
  DEVICE_VARIANT := V9 R0 UART
  DEVICE_DTS_DIR := ../dts
  DEVICE_DTS := zx279128s-zte-zxhn-h196a-v9
  KERNEL_NAME := zImage
  KERNEL := kernel-bin | append-dtb
  KERNEL_INITRAMFS := kernel-bin | append-dtb
  KERNEL_INITRAMFS_SUFFIX := .zImage
  IMAGES :=
endef
TARGET_DEVICES += zte_zxhn-h196a-v9

$(eval $(call BuildImage))
