#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

namespace cell {
using Millis = int64_t;

struct Settings {
    char ssid[33] = {}, pass[65] = {}, api[161] = {}, key[129] = {};
    int device = 1, reason = 1;
    int stable = 30, interval = 250, threshold = 180, retry = 10, heartbeat = 30;

    bool ready() const { return ssid[0] && api[0] && key[0]; }

    bool set(const char* field, const char* value) {
        size_t n = strlen(value);
        if (!n) return false;
        for (auto p = value; *p; ++p) if ((unsigned char)*p < 32) return false;
        if (!strcmp(field, "ssid") && n < sizeof(ssid)) strcpy(ssid, value);
        else if (!strcmp(field, "pass") && n < sizeof(pass)) strcpy(pass, value);
        else if (!strcmp(field, "key") && n < sizeof(key) && !strchr(value, ' '))
            strcpy(key, value);
        else if (!strcmp(field, "api") && n < sizeof(api) && n > 8 &&
                 !strncmp(value, "https://", 8) && !strpbrk(value + 8, "/@?# "))
            strcpy(api, value);
        else {
            if (n > 9 || strspn(value, "0123456789") != n) return false;
            int x = atoi(value);
            if (x < 1) return false;
            if (!strcmp(field, "device")) device = x;
            else if (!strcmp(field, "reason")) reason = x;
            else if (!strcmp(field, "stable") && x <= 5000) stable = x;
            else if (!strcmp(field, "interval") && x <= 60000) interval = x;
            else if (!strcmp(field, "threshold") && x <= 86400) threshold = x;
            else if (!strcmp(field, "retry") && x <= 3600) retry = x;
            else if (!strcmp(field, "heartbeat") && x <= 3600) heartbeat = x;
            else return false;
        }
        return true;
    }
};

struct Filter {
    bool raw = false, stable = false;
    Millis changed = 0;
    bool rising(Millis t, bool level, int delayMs) {
        if (level != raw) { raw = level; changed = t; }
        if (raw != stable && t - changed >= delayMs) {
            stable = raw;
            return stable;
        }
        return false;
    }
};

struct Event {
    char id[56];
    int device, shift, reason;
    Millis start, end;  // end == 0 denotes a passage
    bool vibration;
    const char* path() const { return end ? "/stops" : "/passages"; }

    static void iso(Millis ms, char* out) {
        time_t t = ms / 1000;
        struct tm utc = {};
#ifdef _WIN32
        gmtime_s(&utc, &t);
#else
        gmtime_r(&t, &utc);
#endif
        strftime(out, 21, "%Y-%m-%dT%H:%M:%S", &utc);
        snprintf(out + 19, 8, ".%03dZ", int(ms % 1000));
    }

    void json(char* out, size_t capacity) const {
        char a[32], b[32], code[20] = "null";
        iso(start, a);
        if (!end) {
            snprintf(out, capacity, R"({"device_id":%d,"event_id":"%s","observed_at":"%s"})",
                     device, id, a);
            return;
        }
        iso(end, b);
        if (reason) snprintf(code, sizeof(code), "%d", reason);
        snprintf(out, capacity,
            R"({"shift_id":%d,"event_id":"%s","starts_at":"%s","ends_at":"%s","reason_id":%s,"vibration":%s})",
            shift, id, a, b, code, vibration ? "true" : "false");
    }
};

struct Journal {
    static const int capacity = 64;
    Event events[capacity] = {};
    unsigned head = 0, count = 0, lost = 0;
    Millis firstLoss = 0;
    void append(const Event& e) {
        if (count == capacity) {
            if (!lost) firstLoss = e.start;
            ++lost;
            return;
        }
        events[(head + count++) % capacity] = e;
    }
    bool peek(Event& e) const {
        if (!count) return false;
        e = events[head];
        return true;
    }
    bool acknowledge(const char* id, int status) {
        if (!count || strcmp(events[head].id, id) || (status != 200 && status != 201))
            return false;
        head = (head + 1) % capacity;
        --count;
        return true;
    }
};

class Tracker {
    Filter beam, shake, button;
    int shift = 0;
    Millis from = 0, until = 0, last = -1, due = -1, clock = -1;
    bool vibrating = false, suggested = false;
    unsigned session = 0, seq = 0;

    void emit(Millis start, Millis end) {
        Event e = {};
        e.device = config.device;
        e.shift = shift;
        e.start = start;
        e.end = end;
        e.reason = end && suggested ? config.reason : 0;
        e.vibration = end && vibrating;
        snprintf(e.id, sizeof(e.id), "%08x-%lld-%u", session, (long long)start, ++seq);
        queue.append(e);
    }

    void closeGap(Millis t) {
        if (due >= 0 && t > due) emit(due, t);
        due = -1;
        vibrating = suggested = false;
    }

public:
    Settings config;
    Journal queue;
    unsigned passages = 0;
    void boot(unsigned nonce) { session = nonce; }

    void plan(int id, Millis begin, Millis end, int seconds) {
        if (seconds > 0 && seconds <= 86400) config.threshold = seconds;
        if (id == shift) return;
        if (shift) closeGap(until);
        shift = id;
        from = begin;
        until = end;
    }

    void tick(Millis t, bool optical, bool vibration, bool pressed) {
        if (t < clock) return;
        clock = t;
        if (shift && t >= until) {
            closeGap(until);
            shift = 0;
        }
        bool edge = beam.rising(t, optical, config.stable);
        shake.rising(t, vibration, config.stable);
        bool click = button.rising(t, pressed, config.stable);
        if (due >= 0 && t >= due) {
            vibrating |= shake.stable;
            suggested |= click;
        }
        if (!edge || (last >= 0 && t - last < config.interval)) return;
        closeGap(t);
        emit(t, 0);
        ++passages;
        last = t;
        if (shift && t >= from) due = t + 1000LL * config.threshold;
    }
};
} // namespace cell
