#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <BLEDevice.h>
#include <esp_timer.h>
#include "tracker.h"
String rootCA, pendingCA;
bool enteringCA = false;

using namespace cell;
constexpr int BEAM = 25, VIBRATION = 26, BUTTON = 27;
const char* SERVICE = "e7043400-6a1a-47c0-b437-3059c3d6c601";
const char* DEVICE_ID = "e7043401-6a1a-47c0-b437-3059c3d6c601";
Settings active, draft;
Preferences nvs;
Tracker tracker;
SemaphoreHandle_t guard;
Millis offset = 0;
bool synced = false;
Millis uptime() { return esp_timer_get_time() / 1000; }

struct Callbacks : BLEServerCallbacks {
    void onDisconnect(BLEServer* server) override { server->startAdvertising(); }
} callbacks;

void startBle() {
    BLEDevice::init("CellTracker");
    auto server = BLEDevice::createServer();
    server->setCallbacks(&callbacks);
    auto service = server->createService(SERVICE);
    auto characteristic = service->createCharacteristic(DEVICE_ID, BLECharacteristic::PROPERTY_READ);
    characteristic->setValue(std::to_string(active.device));
    service->start();
    BLEDevice::getAdvertising()->addServiceUUID(SERVICE);
    BLEDevice::startAdvertising();
}

int post(const char* path, const char* body, String& answer) {
    WiFiClientSecure tls;
    tls.setCACert(rootCA.c_str());
    HTTPClient http;
    if (!http.begin(tls, String(active.api) + path)) return -1;
    http.setConnectTimeout(5000);
    http.setTimeout(5000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", active.key);
    int status = http.POST(String(body));
    if (status == 200 || status == 201) answer = http.getString();
    http.end();
    return status;
}

bool heartbeat() {
    String reply;
    if (post("/device/heartbeat", "{}", reply) != 200) return false;
    JsonDocument doc;
    if (deserializeJson(doc, reply) || doc["device_id"].as<int>() != active.device)
        return false;
    Millis server = doc["server_ms"].as<Millis>();
    int id = doc["shift_id"] | 0;
    Millis start = doc["start_ms"].as<Millis>(), end = doc["end_ms"].as<Millis>();
    int threshold = doc["stop_threshold_seconds"] | 0;
    if (server < 1700000000000LL || (id && !(start <= server && server < end)))
        return false;
    xSemaphoreTake(guard, portMAX_DELAY);
    offset = server - uptime();
    tracker.plan(id, start, end, threshold);
    synced = true;
    xSemaphoreGive(guard);
    Serial.printf("heartbeat shift=%d threshold=%ds\n", id, threshold);
    return true;
}

bool deliver() {
    Event e;
    xSemaphoreTake(guard, portMAX_DELAY);
    bool available = tracker.queue.peek(e);
    xSemaphoreGive(guard);
    if (!available) return true;
    char payload[384];
    e.json(payload, sizeof(payload));
    String reply;
    int status = post(e.path(), payload, reply);
    JsonDocument result;
    if (deserializeJson(result, reply) || strcmp(result["event_id"] | "", e.id)) {
        Serial.printf("retry %s HTTP=%d\n", e.id, status);
        return false;
    }
    xSemaphoreTake(guard, portMAX_DELAY);
    bool done = tracker.queue.acknowledge(e.id, status);
    xSemaphoreGive(guard);
    Serial.printf("sent %s HTTP=%d\n", e.id, status);
    return done;
}

void network(void*) {
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(false);
    WiFi.begin(active.ssid, active.pass);
    configTime(0, 0, "pool.ntp.org", "time.google.com");
    Millis reconnect = uptime() + active.retry * 1000LL;
    Millis beat = 0, send = 0;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(100));
        Millis now = uptime();
        if (WiFi.status() != WL_CONNECTED) {
            beat = 0;
            if (now >= reconnect) {
                WiFi.reconnect();
                reconnect = now + active.retry * 1000LL;
            }
            continue;
        }
        if (time(nullptr) < 1700000000) continue;  // TLS needs a valid clock
        if (now >= beat) {
            bool ok = heartbeat();
            beat = uptime() + 1000LL * (ok ? active.heartbeat : active.retry);
            if (!ok) Serial.println("Check API, CA, device and key");
        }
        if (synced && now >= send && !deliver())
            send = uptime() + active.retry * 1000LL;
    }
}

void command(String line) {
    if (line == "ca") {
        enteringCA = true;
        pendingCA = "";
        Serial.println("Paste one public PEM CA certificate, then save");
    } else if (enteringCA) {
        if (pendingCA.length() + line.length() > 4096 ||
            (!pendingCA.length() && line != "-----BEGIN CERTIFICATE-----")) {
            enteringCA = false;
            pendingCA = "";
            Serial.println("Invalid certificate");
            return;
        }
        pendingCA += line + "\n";
        if (line == "-----END CERTIFICATE-----") {
            enteringCA = false;
            Serial.println("CA staged. Save and reboot.");
        }
    } else if (line.startsWith("set ")) {
        int i = line.indexOf(' ', 4);
        bool ok = i > 4 && draft.set(line.substring(4, i).c_str(), line.substring(i+1).c_str());
        Serial.println(ok ? "OK (save then reboot)" : "Invalid value");
    } else if (line == "save") {
        bool ok = draft.ready() && nvs.putBytes("cfg", &draft, sizeof(draft)) == sizeof(draft);
        if (ok && pendingCA.length())
            ok = nvs.putString("ca", pendingCA) > 0;
        Serial.println(ok ? "Saved. Reboot to apply." : "Incomplete or write error");
    } else if (line == "reset" || line == "reboot") {
        xSemaphoreTake(guard, portMAX_DELAY);
        if (tracker.queue.count) {
            xSemaphoreGive(guard);
            Serial.println("Pending events. Retry after delivery.");
            return;
        }
        if (line == "reset") {
            nvs.remove("cfg");
            nvs.remove("ca");
        }
        if (!tracker.queue.lost) nvs.remove("session");
        Serial.flush();
        ESP.restart();
    } else if (line == "status") {
        xSemaphoreTake(guard, portMAX_DELAY);
        Serial.printf("device=%d sync=%d passages=%u queued=%u lost=%u firstLoss=%lld\n",
            active.device, synced, tracker.passages, tracker.queue.count,
            tracker.queue.lost, (long long)tracker.queue.firstLoss);
        xSemaphoreGive(guard);
    } else {
        Serial.println("set <ssid|pass|api|device|key|reason|stable|interval|threshold|retry|heartbeat> <value>");
        Serial.println("ca | save | status | reboot | reset | help");
    }
}

void setup() {
    Serial.begin(115200);
    pinMode(BEAM, INPUT_PULLUP);
    pinMode(VIBRATION, INPUT_PULLUP);
    pinMode(BUTTON, INPUT_PULLUP);
    nvs.begin("cell", false);
    if (nvs.getBytesLength("cfg") == sizeof(active))
        nvs.getBytes("cfg", &active, sizeof(active));
    rootCA = nvs.getString("ca", "");
    long long previous = nvs.getLong64("session", 0);
    if (previous) Serial.printf("INCOMPLETE: check previous session from %lld ms UTC\n", previous);
    draft = active;
    tracker.config = active;
    tracker.boot(esp_random());
    guard = xSemaphoreCreateMutex();
    startBle();
    command("help");
    if (active.ready() && rootCA.length())
        xTaskCreatePinnedToCore(network, "uplink", 12288, nullptr, 1, nullptr, 0);
    else Serial.println("Set configuration and CA via Serial before HTTPS");
}

void loop() {
    static String line;
    static unsigned recorded = 0, dropped = 0;
    static char lastId[56] = {};
    if (Serial.available()) {
        char c = Serial.read();
        if (c == '\n') { command(line); line = ""; }
        else if (c != '\r' && line.length() < 220) line += c;
    }
    xSemaphoreTake(guard, portMAX_DELAY);
    if (synced) {
        static bool marked = false;
        if (!marked) marked = nvs.putLong64("session", uptime() + offset) != 0;
        tracker.tick(uptime() + offset, !digitalRead(BEAM), !digitalRead(VIBRATION),
                     !digitalRead(BUTTON));
        Journal& q = tracker.queue;
        if (q.count) {
            Event& newest = q.events[(q.head + q.count - 1) % Journal::capacity];
            if (strcmp(lastId, newest.id)) {
                strcpy(lastId, newest.id);
                Serial.printf("queued %s %s\n", newest.path(), newest.id);
            }
        }
        unsigned written = tracker.passages;
        if (written != recorded) {
            Serial.printf("passage=%u queued=%u\n", written, q.count);
            recorded = written;
        }
        if (q.lost != dropped) {
            Serial.printf("INCOMPLETE lost=%u since=%lld\n", q.lost, (long long)q.firstLoss);
            dropped = q.lost;
        }
    }
    xSemaphoreGive(guard);
    delay(2);
}
