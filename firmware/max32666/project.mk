# MAX32666FTHR 工程配置（这个文件才是需要改的）

# MSDK 位置（相对本目录）：D:\EEworld\vendor\msdk
MAXIM_PATH ?= ../../vendor/msdk

# 家族名，官方约定：板子是 MAX32666FTHR，但 MSDK 的目标名是 MAX32665
TARGET := MAX32665
BOARD  := FTHR

# 板子是 MAX32666（安全版），但我们不用安全启动
SBT = 0

# FTHR 板上 flash 控制器不支持非对齐访问
PROJ_CFLAGS += -mno-unaligned-access

DEBUG = 0

# 输出名
PROJECT := max32666
