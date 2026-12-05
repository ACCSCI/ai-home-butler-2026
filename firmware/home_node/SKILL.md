---
{
  "name": "smart_home",
  "description": "Control the ESP32-S3 smart home living room RGB light over LAN HTTP (turn on/off, toggle, brightness, colors, and lighting scenes). Use whenever the user asks to control the smart home light, living room light, lamp, brightness, color, or scene.",
  "metadata": {
    "cap_groups": [
      "cap_http_request"
    ],
    "manage_mode": "readonly"
  }
}
---

# Smart Home Light Control (ESP32-S3 Node)

The smart home node runs on the local Wi-Fi network:
- **Primary URL**: `http://192.168.10.111` (mDNS: `http://home-node.local`)
- **Device**: Living room dimmable RGB light (`living_room_light`) + physical wall switch (BOOT button).

Use the `http_request` tool to query or control it:

## 1. Check Status
- **Method**: `GET`
- **URL**: `http://192.168.10.111/api/home/status`
- Returns JSON: `{"ok":true,"device":"living_room_light","on":true,"brightness":70,"r":255,"g":190,"b":110,"scene":"warm",...}`

## 2. Control Light (Power / Color / Brightness / Scene)
- **Method**: `POST`
- **URL**: `http://192.168.10.111/api/home/light`
- **Headers**: `{"Content-Type": "application/json"}`
- **Body** (include any fields needed):
  - Power only: `{"on": true}` or `{"on": false}`
  - Brightness (0-100): `{"brightness": 80}`
  - Named color: `{"color": "blue", "brightness": 70}`
    - Supported colors: `red`, `green`, `blue`, `white`, `warm`, `cool`, `orange`, `yellow`, `purple`, `cyan`, `pink`
  - Custom RGB: `{"r": 255, "g": 120, "b": 40, "brightness": 80}`
  - Scene preset: `{"scene": "warm"}`
    - Supported scenes: `warm` (relax), `reading` (bright cool white), `night` (dim warm night light), `party` (bright purple), `off`

## 3. Toggle Power
- **Method**: `POST`
- **URL**: `http://192.168.10.111/api/home/toggle`
- **Body**: `{}`

If `http://192.168.10.111` fails to connect, retry with `http://home-node.local`.
