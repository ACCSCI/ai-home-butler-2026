#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "cJSON.h"
#include "driver/gpio.h"
#include "driver/rmt_tx.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "mdns.h"
#include "nvs_flash.h"

#include "wifi_secrets.h"

static const char *TAG = "home_node";

/* ESP32-S3-DevKitC-1 uses GPIO48 (v1.0) or GPIO38 (v1.1/clones) for the onboard WS2812. */
#define LED_GPIO_A      48
#define LED_GPIO_B      38
#define BOOT_BTN_GPIO   0
#define RMT_RES_HZ      10000000 /* 10 MHz => 1 tick = 0.1 us */

typedef struct {
    SemaphoreHandle_t lock;
    bool on;
    uint8_t brightness; /* 0..100 */
    uint8_t r;
    uint8_t g;
    uint8_t b;
    char scene[24];
    char ip_str[20];
    bool wifi_up;
} home_state_t;

static home_state_t s_state;
static rmt_channel_handle_t s_led_ch_a;
static rmt_channel_handle_t s_led_ch_b;
static rmt_encoder_handle_t s_led_enc_a;
static rmt_encoder_handle_t s_led_enc_b;

static void ws2812_init(void)
{
    rmt_bytes_encoder_config_t enc_cfg = {
        .bit0 = { .level0 = 1, .duration0 = 3, .level1 = 0, .duration1 = 9 },
        .bit1 = { .level0 = 1, .duration0 = 9, .level1 = 0, .duration1 = 3 },
        .flags.msb_first = 1,
    };
    ESP_ERROR_CHECK(rmt_new_bytes_encoder(&enc_cfg, &s_led_enc_a));
    ESP_ERROR_CHECK(rmt_new_bytes_encoder(&enc_cfg, &s_led_enc_b));

    rmt_tx_channel_config_t ch_a = {
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .gpio_num = LED_GPIO_A,
        .mem_block_symbols = 64,
        .resolution_hz = RMT_RES_HZ,
        .trans_queue_depth = 2,
    };
    if (rmt_new_tx_channel(&ch_a, &s_led_ch_a) == ESP_OK) {
        rmt_enable(s_led_ch_a);
    }

    rmt_tx_channel_config_t ch_b = {
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .gpio_num = LED_GPIO_B,
        .mem_block_symbols = 64,
        .resolution_hz = RMT_RES_HZ,
        .trans_queue_depth = 2,
    };
    if (rmt_new_tx_channel(&ch_b, &s_led_ch_b) == ESP_OK) {
        rmt_enable(s_led_ch_b);
    }
}

static void ws2812_apply_locked(void)
{
    uint8_t r = 0, g = 0, b = 0;
    if (s_state.on && s_state.brightness > 0) {
        uint32_t scale = s_state.brightness;
        r = (uint8_t)((s_state.r * scale) / 100u);
        g = (uint8_t)((s_state.g * scale) / 100u);
        b = (uint8_t)((s_state.b * scale) / 100u);
    }
    uint8_t grb[3] = { g, r, b };
    rmt_transmit_config_t tx_cfg = { .loop_count = 0 };

    if (s_led_ch_a && s_led_enc_a) {
        if (rmt_transmit(s_led_ch_a, s_led_enc_a, grb, sizeof(grb), &tx_cfg) == ESP_OK) {
            rmt_tx_wait_all_done(s_led_ch_a, 200);
        }
    }
    if (s_led_ch_b && s_led_enc_b) {
        if (rmt_transmit(s_led_ch_b, s_led_enc_b, grb, sizeof(grb), &tx_cfg) == ESP_OK) {
            rmt_tx_wait_all_done(s_led_ch_b, 200);
        }
    }
}

static bool apply_named_color(const char *name, uint8_t *r, uint8_t *g, uint8_t *b)
{
    if (!name || !name[0]) return false;
    if (strcasecmp(name, "red") == 0) { *r = 255; *g = 0; *b = 0; return true; }
    if (strcasecmp(name, "green") == 0) { *r = 0; *g = 255; *b = 0; return true; }
    if (strcasecmp(name, "blue") == 0) { *r = 0; *g = 120; *b = 255; return true; }
    if (strcasecmp(name, "white") == 0) { *r = 255; *g = 255; *b = 255; return true; }
    if (strcasecmp(name, "warm") == 0) { *r = 255; *g = 190; *b = 110; return true; }
    if (strcasecmp(name, "cool") == 0) { *r = 200; *g = 230; *b = 255; return true; }
    if (strcasecmp(name, "orange") == 0) { *r = 255; *g = 110; *b = 0; return true; }
    if (strcasecmp(name, "yellow") == 0) { *r = 255; *g = 220; *b = 20; return true; }
    if (strcasecmp(name, "purple") == 0) { *r = 180; *g = 40; *b = 255; return true; }
    if (strcasecmp(name, "cyan") == 0) { *r = 0; *g = 230; *b = 230; return true; }
    if (strcasecmp(name, "pink") == 0) { *r = 255; *g = 60; *b = 150; return true; }
    return false;
}

static void apply_scene_locked(const char *scene)
{
    if (!scene || !scene[0]) return;
    if (strcasecmp(scene, "off") == 0) {
        s_state.on = false;
        strlcpy(s_state.scene, "off", sizeof(s_state.scene));
    } else if (strcasecmp(scene, "warm") == 0 || strcasecmp(scene, "relax") == 0) {
        s_state.on = true;
        s_state.brightness = 70;
        s_state.r = 255; s_state.g = 190; s_state.b = 110;
        strlcpy(s_state.scene, "warm", sizeof(s_state.scene));
    } else if (strcasecmp(scene, "cool") == 0 || strcasecmp(scene, "reading") == 0) {
        s_state.on = true;
        s_state.brightness = 100;
        s_state.r = 220; s_state.g = 240; s_state.b = 255;
        strlcpy(s_state.scene, "reading", sizeof(s_state.scene));
    } else if (strcasecmp(scene, "night") == 0) {
        s_state.on = true;
        s_state.brightness = 15;
        s_state.r = 255; s_state.g = 140; s_state.b = 50;
        strlcpy(s_state.scene, "night", sizeof(s_state.scene));
    } else if (strcasecmp(scene, "party") == 0) {
        s_state.on = true;
        s_state.brightness = 90;
        s_state.r = 180; s_state.g = 40; s_state.b = 255;
        strlcpy(s_state.scene, "party", sizeof(s_state.scene));
    }
}

static esp_err_t send_status_json(httpd_req_t *req)
{
    cJSON *root = cJSON_CreateObject();
    if (!root) {
        httpd_resp_send_500(req);
        return ESP_ERR_NO_MEM;
    }

    xSemaphoreTake(s_state.lock, portMAX_DELAY);
    cJSON_AddBoolToObject(root, "ok", true);
    cJSON_AddStringToObject(root, "device", "living_room_light");
    cJSON_AddStringToObject(root, "hostname", "home-node.local");
    cJSON_AddStringToObject(root, "ip", s_state.ip_str);
    cJSON_AddBoolToObject(root, "on", s_state.on);
    cJSON_AddNumberToObject(root, "brightness", s_state.brightness);
    cJSON_AddNumberToObject(root, "r", s_state.r);
    cJSON_AddNumberToObject(root, "g", s_state.g);
    cJSON_AddNumberToObject(root, "b", s_state.b);
    cJSON_AddStringToObject(root, "scene", s_state.scene);
    cJSON_AddNumberToObject(root, "uptime_s", (double)(esp_timer_get_time() / 1000000LL));
    xSemaphoreGive(s_state.lock);

    char *out = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    if (!out) {
        httpd_resp_send_500(req);
        return ESP_ERR_NO_MEM;
    }

    httpd_resp_set_type(req, "application/json; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    esp_err_t err = httpd_resp_send(req, out, HTTPD_RESP_USE_STRLEN);
    free(out);
    return err;
}

static esp_err_t status_get_handler(httpd_req_t *req)
{
    return send_status_json(req);
}

static esp_err_t light_post_handler(httpd_req_t *req)
{
    int len = req->content_len;
    if (len <= 0 || len > 1024) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Invalid JSON body");
    }
    char *buf = calloc(1, (size_t)len + 1);
    if (!buf) {
        httpd_resp_send_500(req);
        return ESP_ERR_NO_MEM;
    }
    int got = 0;
    while (got < len) {
        int r = httpd_req_recv(req, buf + got, len - got);
        if (r <= 0) {
            free(buf);
            return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Body read failed");
        }
        got += r;
    }

    cJSON *body = cJSON_Parse(buf);
    free(buf);
    if (!body || !cJSON_IsObject(body)) {
        cJSON_Delete(body);
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Expected JSON object");
    }

    xSemaphoreTake(s_state.lock, portMAX_DELAY);
    bool explicit_on = false;
    bool requested_change = false;

    cJSON *scene = cJSON_GetObjectItemCaseSensitive(body, "scene");
    if (cJSON_IsString(scene)) {
        apply_scene_locked(scene->valuestring);
        requested_change = true;
    }

    cJSON *color = cJSON_GetObjectItemCaseSensitive(body, "color");
    if (cJSON_IsString(color) && apply_named_color(color->valuestring, &s_state.r, &s_state.g, &s_state.b)) {
        strlcpy(s_state.scene, color->valuestring, sizeof(s_state.scene));
        requested_change = true;
    }

    cJSON *r_it = cJSON_GetObjectItemCaseSensitive(body, "r");
    cJSON *g_it = cJSON_GetObjectItemCaseSensitive(body, "g");
    cJSON *b_it = cJSON_GetObjectItemCaseSensitive(body, "b");
    if (cJSON_IsNumber(r_it) || cJSON_IsNumber(g_it) || cJSON_IsNumber(b_it)) {
        if (cJSON_IsNumber(r_it)) s_state.r = (uint8_t)(r_it->valueint < 0 ? 0 : (r_it->valueint > 255 ? 255 : r_it->valueint));
        if (cJSON_IsNumber(g_it)) s_state.g = (uint8_t)(g_it->valueint < 0 ? 0 : (g_it->valueint > 255 ? 255 : g_it->valueint));
        if (cJSON_IsNumber(b_it)) s_state.b = (uint8_t)(b_it->valueint < 0 ? 0 : (b_it->valueint > 255 ? 255 : b_it->valueint));
        strlcpy(s_state.scene, "custom", sizeof(s_state.scene));
        requested_change = true;
    }

    cJSON *br = cJSON_GetObjectItemCaseSensitive(body, "brightness");
    if (cJSON_IsNumber(br)) {
        int v = br->valueint;
        s_state.brightness = (uint8_t)(v < 0 ? 0 : (v > 100 ? 100 : v));
        requested_change = true;
    }

    cJSON *on_it = cJSON_GetObjectItemCaseSensitive(body, "on");
    if (cJSON_IsBool(on_it)) {
        s_state.on = cJSON_IsTrue(on_it);
        explicit_on = true;
    } else if (requested_change && !explicit_on && strcasecmp(s_state.scene, "off") != 0) {
        s_state.on = true;
    }

    ws2812_apply_locked();
    ESP_LOGI(TAG, "Light updated: on=%d br=%u rgb=(%u,%u,%u) scene=%s",
             (int)s_state.on, s_state.brightness, s_state.r, s_state.g, s_state.b, s_state.scene);
    xSemaphoreGive(s_state.lock);

    cJSON_Delete(body);
    return send_status_json(req);
}

static esp_err_t toggle_post_handler(httpd_req_t *req)
{
    xSemaphoreTake(s_state.lock, portMAX_DELAY);
    s_state.on = !s_state.on;
    ws2812_apply_locked();
    ESP_LOGI(TAG, "Light toggled via HTTP: on=%d", (int)s_state.on);
    xSemaphoreGive(s_state.lock);
    return send_status_json(req);
}

static void start_http_server(void)
{
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.server_port = 80;
    cfg.lru_purge_enable = true;

    httpd_handle_t server = NULL;
    if (httpd_start(&server, &cfg) != ESP_OK) {
        ESP_LOGE(TAG, "Failed to start HTTP server");
        return;
    }
    const httpd_uri_t routes[] = {
        { .uri = "/", .method = HTTP_GET, .handler = status_get_handler },
        { .uri = "/api/home/status", .method = HTTP_GET, .handler = status_get_handler },
        { .uri = "/api/home/light", .method = HTTP_POST, .handler = light_post_handler },
        { .uri = "/api/home/toggle", .method = HTTP_POST, .handler = toggle_post_handler },
    };
    for (size_t i = 0; i < sizeof(routes) / sizeof(routes[0]); i++) {
        httpd_register_uri_handler(server, &routes[i]);
    }
    ESP_LOGI(TAG, "HTTP server ready on port 80");
}

static void start_mdns(void)
{
    if (mdns_init() == ESP_OK) {
        mdns_hostname_set("home-node");
        mdns_instance_name_set("ESP32-S3 Smart Home Light");
        mdns_service_add("SmartHome", "_http", "_tcp", 80, NULL, 0);
        ESP_LOGI(TAG, "mDNS started: http://home-node.local");
    }
}

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xSemaphoreTake(s_state.lock, portMAX_DELAY);
        s_state.wifi_up = false;
        s_state.ip_str[0] = '\0';
        xSemaphoreGive(s_state.lock);
        ESP_LOGW(TAG, "Wi-Fi disconnected, retrying...");
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;
        xSemaphoreTake(s_state.lock, portMAX_DELAY);
        snprintf(s_state.ip_str, sizeof(s_state.ip_str), IPSTR, IP2STR(&ev->ip_info.ip));
        s_state.wifi_up = true;
        xSemaphoreGive(s_state.lock);
        ESP_LOGI(TAG, "HOME_NODE_READY ip=%s host=home-node.local", s_state.ip_str);
    }
}

static void button_task(void *arg)
{
    (void)arg;
    gpio_config_t io = {
        .pin_bit_mask = 1ULL << BOOT_BTN_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    gpio_config(&io);

    int last = 1;
    while (1) {
        int cur = gpio_get_level(BOOT_BTN_GPIO);
        if (last == 1 && cur == 0) {
            vTaskDelay(pdMS_TO_TICKS(40));
            if (gpio_get_level(BOOT_BTN_GPIO) == 0) {
                xSemaphoreTake(s_state.lock, portMAX_DELAY);
                s_state.on = !s_state.on;
                ws2812_apply_locked();
                ESP_LOGI(TAG, "Wall switch pressed: on=%d", (int)s_state.on);
                xSemaphoreGive(s_state.lock);
            }
        }
        last = cur;
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }

    s_state.lock = xSemaphoreCreateMutex();
    s_state.on = true;
    s_state.brightness = 40;
    s_state.r = 255;
    s_state.g = 190;
    s_state.b = 110;
    strlcpy(s_state.scene, "warm", sizeof(s_state.scene));

    ws2812_init();
    xSemaphoreTake(s_state.lock, portMAX_DELAY);
    ws2812_apply_locked();
    xSemaphoreGive(s_state.lock);

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t wcfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&wcfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL));

    wifi_config_t sta = {0};
    strlcpy((char *)sta.sta.ssid, HOME_WIFI_SSID, sizeof(sta.sta.ssid));
    strlcpy((char *)sta.sta.password, HOME_WIFI_PASS, sizeof(sta.sta.password));
    sta.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &sta));
    ESP_ERROR_CHECK(esp_wifi_start());

    start_mdns();
    start_http_server();
    xTaskCreate(button_task, "btn", 2048, NULL, 4, NULL);
}
