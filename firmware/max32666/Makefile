# MAX32666FTHR 边缘控制器工程
#
# 构建（需要 arm-none-eabi-gcc + make）：
#   make -j8
# 烧录（pyocd，DAPLink 调试器）：
#   pyocd flash -t max32666 build/max32666.elf
#
# 依赖：D:\EEworld\vendor\msdk（ADI MSDK，git clone 而来）
# 详见 docs/hardware.md 与 README.md

# 这个文件是从 MSDK 的 Examples/MAX32665/Hello_World/Makefile 原样复制过来的
# 核心 Makefile（官方注明不要改），所有项目配置写在 project.mk 里。

###############################################################################
 #
 # Copyright (C) 2022-2023 Maxim Integrated Products, Inc. (now owned by
 # Analog Devices, Inc.),
 # Copyright (C) 2023-2024 Analog Devices, Inc.
 #
 # Licensed under the Apache License, Version 2.0 (the "License");
 # you may not use this file except in compliance with the License.
 # You may obtain a copy of the License at
 #
 #     http://www.apache.org/licenses/LICENSE-2.0
 #
 # Unless required by applicable law or agreed to in writing, software
 # distributed under the License is distributed on an "AS IS" BASIS,
 # WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 # See the License for the specific language governing permissions and
 # limitations under the License.
 #
 ##############################################################################

ifeq "$(TARGET)" ""
TARGET := MAX32665
TARGET_UC := MAX32665
TARGET_LC := max32665
else
TARGET_UC := $(subst m,M,$(subst a,A,$(subst x,X,$(TARGET))))
TARGET_LC := $(subst M,m,$(subst A,a,$(subst X,x,$(TARGET))))
endif

BOARD ?= EvKit_V1

ifneq "$(MAXIM_PATH)" ""
MAXIM_PATH := $(subst \,/,$(MAXIM_PATH))
LIBS_DIR := $(abspath $(MAXIM_PATH)/Libraries)
CMSIS_ROOT := $(LIBS_DIR)/CMSIS
endif

PROJECTMK ?= $(abspath ./project.mk)
include $(PROJECTMK)

ifeq "$(MAXIM_PATH)" ""
DEPTH := ../../vendor/msdk
MAXIM_PATH := $(abspath $(DEPTH))
else
MAXIM_PATH := $(subst \,/,$(MAXIM_PATH))
endif

LIBS_DIR := $(abspath $(MAXIM_PATH)/Libraries)
CMSIS_ROOT := $(LIBS_DIR)/CMSIS

TARGET_UC := $(subst m,M,$(subst a,A,$(subst x,X,$(TARGET))))
TARGET_LC := $(subst M,m,$(subst A,a,$(subst X,x,$(TARGET))))

export TARGET
export TARGET_UC
export TARGET_LC
export CMSIS_ROOT

VPATH += .
VPATH += src

IPATH += .
IPATH += include

AUTOSEARCH ?= 1
ifeq ($(AUTOSEARCH), 1)
SRCS += $(wildcard $(addsuffix /*.c, $(VPATH)))
SRCS += $(wildcard $(addsuffix /*.cpp, $(VPATH)))
endif

SRCS := $(SRCS)

PROJECT ?= $(TARGET_LC)

ifeq "$(COMPILER)" ""
COMPILER := GCC
endif

ifeq "$(MAKECMDGOALS)" "release"
MXC_OPTIMIZE_CFLAGS ?= -O2
DEBUG = 0
endif

ifeq ($(DEBUG),1)
MXC_OPTIMIZE_CFLAGS := -Og
endif

MXC_OPTIMIZE_CFLAGS ?= -Og

PROJ_CFLAGS += -Wall
PROJ_CFLAGS += -DMXC_ASSERT_ENABLE

MFLOAT_ABI ?= softfp
export MFLOAT_ABI

VPATH += $(CMSIS_ROOT)/Device/Maxim/$(TARGET_UC)/Source

SBT ?= 0
ifeq ($(SBT), 1)
MAXIM_SBT_DIR ?= $(MAXIM_PATH)/Tools/SBT
MAXIM_SBT_DIR := $(subst \,/,$(MAXIM_SBT_DIR))
export MAXIM_SBT_DIR
endif

ifeq "$(.DEFAULT_GOAL)" ""
ifeq ($(SBT),1)
override .DEFAULT_GOAL := sla
else
override .DEFAULT_GOAL := all
endif
endif

ifeq "$(MAKECMDGOALS)" ""
MAKECMDGOALS:=$(.DEFAULT_GOAL)
endif

ifneq ($(MAKE_TERMOUT),)
PROJ_CFLAGS += -fdiagnostics-color=always
endif

ifneq ($(FORCE_COLOR),)
PROJ_CFLAGS += -fdiagnostics-color=always
endif

ifeq ($(SBT),1)
include $(MAXIM_PATH)/Tools/SBT/SBT-config.mk
endif

include $(LIBS_DIR)/libs.mk

include $(CMSIS_ROOT)/Device/Maxim/$(TARGET_UC)/Source/$(COMPILER)/$(TARGET_LC).mk

ifeq ($(SBT), 1)
include $(MAXIM_PATH)/Tools/SBT/SBT-rules.mk
endif

ifeq "$(MAKECMDGOALS)" ""
MAKECMDGOALS:=$(.DEFAULT_GOAL)
endif

all:
	$(PREFIX)-size --format=berkeley $(BUILD_DIR)/$(PROJECT).elf

libclean:
	$(MAKE)  -f ${PERIPH_DRIVER_DIR}/periphdriver.mk clean.periph

clean:

distclean: clean libclean
