/**
 * @file    main.c
 * @brief   MAX32666FTHR 边缘控制器
 *
 * 角色（见 docs/architecture.md）：
 *   Nano ESP32 的硬件协处理器 —— RGB 状态灯、实体按键确认、心跳、看门狗。
 *
 * 接线（见 docs/assets/wiring-max32666.png）：
 *   MAX JH3 Pin2  P0_9  (UART0 TX)  -> Nano D0 (RX)
 *   MAX JH3 Pin3  P0_10 (UART0 RX)  <- Nano D1 (TX)
 *   MAX JH3 Pin1/13 GND  <-> Nano GND
 *
 * 串口协议 v2（115200 8N1，小端）：
 *   帧 = A5 5A | type(1) | payload_len(1) | payload(n) | crc16(2, CCITT-FALSE, 覆盖 type..payload)
 *
 *   Nano -> MAX:
 *     0x02 nano_ping      payload = seq(1)                       任何有效帧都算“链路活着”
 *     0x10 approval_req   payload = id(1) | ttl_s(1) | text_len(1) | text(n<=32)
 *     0x20 led_set        payload = color(1: 0=red 1=blue 2=green) | on(1)
 *
 *   MAX -> Nano:
 *     0x01 heartbeat      payload = uptime_ms(4) | leds(1) | btn(1) | flags(1)   1 Hz
 *                         flags: bit0 link_ok，bit1 approval_pending，bit2 btn_pressed
 *     0x03 nano_pong      payload = seq(1)
 *     0x11 approval_resp  payload = id(1) | result(1: 0=timeout 1=approved 2=denied 3=busy) | waited_ms(2)
 *     0x21 led_ack        payload = ok(1)
 *
 *   其它 type 收到后忽略。
 *
 * 按键（FTHR 上的 PB1，P1_10，下拉按下为低）：
 *   审批期间 —— 短按 = 批准，按住 >=1.2 s = 拒绝，不按到 ttl 超时 = 超时。
 *
 * 控制台（UART1 → PICO CDC → COM16，115200）单字符命令，回车执行：
 *   ?  帮助      a  模拟一次审批请求（无 Nano 时自测）      h  模拟 Nano 心跳（恢复链路）
 *   l  切换绿灯  s  打印状态
 *
 * 看门狗：3 s 收不到 Nano 的任何有效帧 → 红灯闪（LINK_LOST），恢复后自动回绿灯。
 */

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "board.h"
#include "led.h"
#include "mxc_delay.h"
#include "mxc_device.h"
#include "pb.h"
#include "uart.h"

/* ---------- 协议常量 ---------- */
#define FRAME_SOF0 0xA5u
#define FRAME_SOF1 0x5Au
#define FRAME_TYPE_HEARTBEAT 0x01u
#define FRAME_TYPE_NANO_PING 0x02u
#define FRAME_TYPE_NANO_PONG 0x03u
#define FRAME_TYPE_APPROVAL_REQ 0x10u
#define FRAME_TYPE_APPROVAL_RESP 0x11u
#define FRAME_TYPE_LED_SET 0x20u
#define FRAME_TYPE_LED_ACK 0x21u
#define FRAME_TYPE_ESTOP 0x30u
#define FRAME_MAX_PAYLOAD 40u

#define HEARTBEAT_PERIOD_MS 1000u
#define PRINT_PERIOD_MS 5000u
#define LINK_TIMEOUT_MS 3000u
#define BTN_ESTOP_HOLD_MS 600u
#define BTN_DEBOUNCE_MS 30u

/* Nano 系统状态 */
#define SYS_STATE_IDLE 0u
#define SYS_STATE_BUSY 1u
#define SYS_STATE_PROBLEM 2u

/* 显示模式 */
enum {
    DISP_ATTRACT = 0, /* 还没连过 Nano：三色轮转，证明板子活着 */
    DISP_IDLE,        /* 空闲在线：绿灯常亮 */
    DISP_BUSY,        /* Agent 忙碌中：蓝灯闪烁 */
    DISP_PROBLEM,     /* 异常/故障：红灯快闪 */
    DISP_LINK_LOST,   /* 链路丢失：红灯闪烁 */
    DISP_ESTOP        /* 刚触发物理急停：紫红提示 1.2s */
};

/* ---------- 状态 ---------- */
static uint32_t g_uptime_ms;

static uint8_t g_leds; /* bit0 red, bit1 blue, bit2 green */
static const uint8_t g_led_bits[3] = { 0x01u, 0x02u, 0x04u };

static int g_disp;
static uint32_t g_disp_until;
static uint32_t g_last_blink;
static uint8_t g_sys_state = SYS_STATE_IDLE;

static int g_seen_nano;
static uint32_t g_last_nano_ms;
static int g_link_ok;

static int g_btn_pressed;
static int g_btn_raw;
static uint32_t g_btn_change_ms;
static uint32_t g_btn_press_ms;
static uint32_t g_btn_sim_until; /* 控制台模拟按住到什么时候 */

static int g_estop_count;

/* 解析状态机 */
static uint8_t g_rx_buf[FRAME_MAX_PAYLOAD];
static uint8_t g_rx_len;
static uint8_t g_rx_need;
static uint8_t g_rx_state; /* 0=sof0 1=sof1 2=type 3=len 4=payload 5=crc_lo 6=crc_hi */
static uint8_t g_rx_type;
static uint16_t g_rx_crc_rx;

/* 控制台行缓冲 */
static char g_con_line[32];
static uint8_t g_con_len;

static uint16_t crc16_ccitt(const uint8_t *data, uint32_t len)
{
    uint16_t crc = 0xFFFFu;
    for (uint32_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

static void uart_write(const uint8_t *buf, int len)
{
    int n = len;
    if (len > 0) {
        MXC_UART_Write(MXC_UART0, (uint8_t *)buf, &n);
    }
}

static void send_frame(uint8_t type, const uint8_t *payload, uint8_t len)
{
    uint8_t frame[6 + FRAME_MAX_PAYLOAD];
    uint8_t n = 0;

    frame[n++] = FRAME_SOF0;
    frame[n++] = FRAME_SOF1;
    frame[n++] = type;
    frame[n++] = len;
    if (len > 0) {
        memcpy(&frame[n], payload, len);
        n += len;
    }
    {
        uint16_t crc = crc16_ccitt(&frame[2], (uint32_t)(len + 2));
        frame[n++] = (uint8_t)(crc & 0xFFu);
        frame[n++] = (uint8_t)(crc >> 8);
    }
    uart_write(frame, n);
}

/* ---------- 显示 ---------- */

static void leds_set(uint8_t bits)
{
    g_leds = bits;
    for (int i = 0; i < 3; i++) {
        if (bits & g_led_bits[i]) {
            LED_On((unsigned int)i);
        } else {
            LED_Off((unsigned int)i);
        }
    }
}

static void disp_set(int mode, uint32_t duration_ms)
{
    g_disp = mode;
    g_disp_until = duration_ms ? (g_uptime_ms + duration_ms) : 0u;
    g_last_blink = 0; /* 立刻刷新一次 */
}

static int disp_for_sys_state(uint8_t state)
{
    if (!g_link_ok) {
        return DISP_LINK_LOST;
    }
    switch (state) {
    case SYS_STATE_BUSY:
        return DISP_BUSY;
    case SYS_STATE_PROBLEM:
        return DISP_PROBLEM;
    default:
        return DISP_IDLE;
    }
}

static void disp_tick(uint32_t now)
{
    int blink_phase = (int)((now / 250u) & 1u);
    int slow_phase = (int)((now / 400u) & 1u);

    if (g_disp == DISP_ESTOP && g_disp_until && now >= g_disp_until) {
        g_disp = disp_for_sys_state(g_sys_state);
        g_disp_until = 0;
    }

    switch (g_disp) {
    case DISP_ATTRACT:
        if (now - g_last_blink >= 250u) {
            static uint8_t ph;
            ph = (uint8_t)((ph + 1u) % 3u);
            leds_set(g_led_bits[ph]);
            g_last_blink = now;
        }
        break;
    case DISP_IDLE:
        leds_set(g_led_bits[LED_GREEN]);
        break;
    case DISP_BUSY:
        leds_set(slow_phase ? g_led_bits[LED_BLUE] : 0u);
        break;
    case DISP_PROBLEM:
        leds_set(blink_phase ? g_led_bits[LED_RED] : 0u);
        break;
    case DISP_LINK_LOST:
        leds_set(blink_phase ? g_led_bits[LED_RED] : 0u);
        break;
    case DISP_ESTOP:
        leds_set(g_led_bits[LED_RED] | g_led_bits[LED_BLUE]);
        break;
    default:
        break;
    }
}

/* ---------- 急停与按键 ---------- */

static void trigger_estop(void)
{
    uint8_t reason = 1;
    g_estop_count++;
    send_frame(FRAME_TYPE_ESTOP, &reason, 1);
    disp_set(DISP_ESTOP, 1200u);
    printf("[MAX32666] ESTOP triggered (#%d)\n", g_estop_count);
}

static void button_tick(uint32_t now)
{
    int raw = PB_Get(0) ? 1 : 0;

    if (g_btn_sim_until && (int32_t)(g_uptime_ms - g_btn_sim_until) < 0) {
        raw = 1;
    }

    if (raw != g_btn_raw) {
        g_btn_raw = raw;
        g_btn_change_ms = now;
        return;
    }
    if ((now - g_btn_change_ms) < BTN_DEBOUNCE_MS) {
        return;
    }

    if (raw && !g_btn_pressed) {
        g_btn_pressed = 1;
        g_btn_press_ms = now;
        printf("[MAX32666] button down\n");
    } else if (!raw && g_btn_pressed) {
        uint32_t held = now - g_btn_press_ms;
        g_btn_pressed = 0;
        printf("[MAX32666] button up (%lums)\n", (unsigned long)held);
        if (held >= BTN_ESTOP_HOLD_MS) {
            trigger_estop();
        }
    }
}

/* ---------- 帧处理 ---------- */

static void handle_frame(uint8_t type, const uint8_t *p, uint8_t len)
{
    /* 任何有效帧都刷新链路时间戳 */
    g_last_nano_ms = g_uptime_ms;
    if (!g_seen_nano) {
        g_seen_nano = 1;
        printf("[MAX32666] link up (first frame type=0x%02X)\n", (unsigned int)type);
    }
    if (!g_link_ok) {
        g_link_ok = 1;
        if (g_disp == DISP_LINK_LOST || g_disp == DISP_ATTRACT) {
            disp_set(disp_for_sys_state(g_sys_state), 0u);
        }
    }

    switch (type) {
    case FRAME_TYPE_NANO_PING:
        if (len >= 2 && p[1] <= SYS_STATE_PROBLEM) {
            g_sys_state = p[1];
            if (g_disp != DISP_ESTOP) {
                int target = disp_for_sys_state(g_sys_state);
                if (g_disp != target) {
                    disp_set(target, 0u);
                }
            }
        }
        if (len >= 1) {
            send_frame(FRAME_TYPE_NANO_PONG, p, 1);
        }
        break;
    default:
        break;
    }
}

static void rx_byte(uint8_t b)
{
    switch (g_rx_state) {
    case 0:
        g_rx_state = (b == FRAME_SOF0) ? 1 : 0;
        break;
    case 1:
        g_rx_state = (b == FRAME_SOF1) ? 2 : (b == FRAME_SOF0 ? 1 : 0);
        break;
    case 2:
        g_rx_type = b;
        g_rx_state = 3;
        break;
    case 3:
        if (b > FRAME_MAX_PAYLOAD) {
            g_rx_state = 0;
        } else {
            g_rx_need = b;
            g_rx_len = 0;
            g_rx_state = (b == 0) ? 5 : 4;
        }
        break;
    case 4:
        g_rx_buf[g_rx_len++] = b;
        if (g_rx_len >= g_rx_need) {
            g_rx_state = 5;
        }
        break;
    case 5:
        g_rx_crc_rx = b;
        g_rx_state = 6;
        break;
    case 6:
        g_rx_crc_rx |= (uint16_t)b << 8;
        {
            uint8_t tmp[2 + FRAME_MAX_PAYLOAD];
            tmp[0] = g_rx_type;
            tmp[1] = g_rx_need;
            if (g_rx_need > 0) {
                memcpy(&tmp[2], g_rx_buf, g_rx_need);
            }
            if (crc16_ccitt(tmp, (uint32_t)(g_rx_need + 2)) == g_rx_crc_rx) {
                handle_frame(g_rx_type, g_rx_buf, g_rx_need);
            }
        }
        g_rx_state = 0;
        break;
    default:
        g_rx_state = 0;
        break;
    }
}

/* ---------- 控制台（无 Nano 时自测用） ---------- */

static void console_help(void)
{
    printf("[MAX32666] console: h=模拟Nano心跳  e=物理急停  s=状态  ?=帮助\n");
}

static void console_cmd(char c)
{
    switch (c) {
    case '?':
        console_help();
        break;
    case 'h':
        printf("[MAX32666] SIM: fake nano heartbeat\n");
        g_last_nano_ms = g_uptime_ms;
        if (!g_seen_nano) {
            g_seen_nano = 1;
            printf("[MAX32666] link up (simulated)\n");
        }
        if (!g_link_ok) {
            g_link_ok = 1;
            disp_set(disp_for_sys_state(g_sys_state), 0u);
        }
        break;
    case 'e':
        trigger_estop();
        break;
    case 's':
        printf("[MAX32666] disp=%d sys=%u link=%d seen=%d leds=0x%02X btn=%d estop=%d t=%lums\n",
               g_disp, (unsigned int)g_sys_state, g_link_ok, g_seen_nano,
               (unsigned int)g_leds, g_btn_pressed, g_estop_count, (unsigned long)g_uptime_ms);
        break;
    default:
        console_help();
        break;
    }
}

static void console_rx(uint8_t b)
{
    if (b == '\r' || b == '\n') {
        if (g_con_len > 0u) {
            console_cmd(g_con_line[0]);
            g_con_len = 0u;
        }
        return;
    }
    if (g_con_len < sizeof(g_con_line) - 1u) {
        g_con_line[g_con_len++] = (char)b;
    }
}

/* ---------- 主循环 ---------- */

int main(void)
{
    int err;

    Board_Init();

    printf("\n[MAX32666] edge controller boot (proto v2)\n");
    printf("[MAX32666] console UART%d @ %d\n", CONSOLE_UART, CONSOLE_BAUD);

    err = MXC_UART_Init(MXC_UART0, 115200, MAP_A);
    if (err != E_NO_ERROR) {
        printf("[MAX32666] UART0 init failed: %d\n", err);
    } else {
        /* FTHR VDDIO is 1.8V; switch P0_9/P0_10 to VDDIOH (3.3V) for ESP32-S3 */
        MXC_GPIO_SetVSSEL(MXC_GPIO0, MXC_GPIO_VSSEL_VDDIOH, MXC_GPIO_PIN_9 | MXC_GPIO_PIN_10);
        printf("[MAX32666] UART0 init ok (P0_9 TX / P0_10 RX @115200, 3.3V VDDIOH)\n");
    }

    if (PB_Init() != E_NO_ERROR) {
        printf("[MAX32666] PB_Init failed\n");
    }

    /* 开局自检：红蓝绿各亮一次 */
    for (int i = 0; i < 3; i++) {
        LED_On((unsigned int)i);
        MXC_Delay(150000);
        LED_Off((unsigned int)i);
    }

    g_btn_raw = PB_Get(0) ? 1 : 0;
    g_btn_pressed = g_btn_raw;

    g_link_ok = 0;
    g_seen_nano = 0;
    disp_set(DISP_ATTRACT, 0u);

    printf("[MAX32666] ready\n");
    console_help();

    uint32_t next_hb = 0;
    uint32_t next_print = 0;

    while (1) {
        uint32_t now = g_uptime_ms;

        /* 收 Nano 的帧（非阻塞） */
        {
            uint8_t buf[16];
            unsigned int got = MXC_UART_ReadRXFIFO(MXC_UART0, buf, sizeof(buf));
            for (unsigned int i = 0; i < got; i++) {
                rx_byte(buf[i]);
            }
        }

        /* 收控制台输入（UART1 已经由 Board_Init 配好） */
        {
            uint8_t cbuf[8];
            unsigned int got = MXC_UART_ReadRXFIFO(MXC_UART1, cbuf, sizeof(cbuf));
            for (unsigned int i = 0; i < got; i++) {
                console_rx(cbuf[i]);
            }
        }

        button_tick(now);

        /* 看门狗：Nano 超过 3 s 没有有效帧 */
        if (g_seen_nano && g_link_ok && (now - g_last_nano_ms) > LINK_TIMEOUT_MS) {
            g_link_ok = 0;
            printf("[MAX32666] link lost (%lums since last frame)\n",
                   (unsigned long)(now - g_last_nano_ms));
            disp_set(DISP_LINK_LOST, 0u);
        }

        disp_tick(now);

        if (now >= next_hb) {
            uint8_t p[7];
            uint8_t flags = 0;
            if (g_link_ok) {
                flags |= 0x01u;
            }
            if (g_btn_pressed) {
                flags |= 0x04u;
            }
            p[0] = (uint8_t)(now & 0xFFu);
            p[1] = (uint8_t)((now >> 8) & 0xFFu);
            p[2] = (uint8_t)((now >> 16) & 0xFFu);
            p[3] = (uint8_t)((now >> 24) & 0xFFu);
            p[4] = g_leds;
            p[5] = (uint8_t)g_btn_pressed;
            p[6] = flags;
            send_frame(FRAME_TYPE_HEARTBEAT, p, sizeof(p));
            next_hb = now + HEARTBEAT_PERIOD_MS;
        }

        if (now >= next_print) {
            printf("[MAX32666] t=%lus sys=%u leds=0x%02X btn=%d link=%d\n",
                   (unsigned long)(now / 1000u), (unsigned int)g_sys_state,
                   (unsigned int)g_leds, g_btn_pressed, g_link_ok);
            next_print = now + PRINT_PERIOD_MS;
        }

        MXC_Delay(1000); /* 1 ms */
        g_uptime_ms++;
    }

    return 0;
}
