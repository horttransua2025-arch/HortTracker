#include <winsock2.h>
#include <stdio.h>
#include <string.h>
#include <string>
#include "scssdk_telemetry.h"
#pragma comment(lib, "ws2_32.lib")
#pragma comment(linker, "/EXPORT:scs_telemetry_init")
#pragma comment(linker, "/EXPORT:scs_telemetry_shutdown")

static SOCKET sock = INVALID_SOCKET;
static sockaddr_in addr;
static std::string game, src, dst, cargo, truck, market;
static bool onJob = false;
static float peak = 0;
static long long income = 0, planned = 0;
static float speed = 0, odo = 0, fuel = 0;
static bool paused = true;
static DWORD last = 0;

static std::string esc(const std::string &s) {
    std::string o;
    for (char c : s) { if (c == '"' || c == '\\') o += '\\'; if ((unsigned char)c >= 32) o += c; }
    return "\"" + o + "\"";
}
static std::string num(double v) { char b[32]; snprintf(b, 32, "%.2f", v); return b; }
static void emit(const std::string &type, const std::string &extra) {
    std::string j = "{\"type\":\"" + type + "\",\"game\":" + esc(game) + ",\"source\":" + esc(src) +
        ",\"destination\":" + esc(dst) + ",\"cargo\":" + esc(cargo) + ",\"truck\":" + esc(truck) +
        ",\"market\":" + esc(market) + ",\"income\":" + std::to_string(income) + ",\"planned\":" + std::to_string(planned) + extra + "}";
    sendto(sock, j.c_str(), (int)j.size(), 0, (sockaddr *)&addr, sizeof(addr));
}
static double value(const scs_named_value_t *a) {
    const scs_value_t &v = a->value;
    if (v.type == SCS_VALUE_TYPE_float) return v.value_float.value;
    if (v.type == SCS_VALUE_TYPE_s64) return (double)v.value_s64.value;
    if (v.type == SCS_VALUE_TYPE_u64) return (double)v.value_u64.value;
    if (v.type == SCS_VALUE_TYPE_s32) return v.value_s32.value;
    if (v.type == SCS_VALUE_TYPE_u32) return v.value_u32.value;
    return 0;
}

SCSAPI_VOID on_config(const scs_event_t, const void *const info, const scs_context_t) {
    auto c = static_cast<const scs_telemetry_configuration_t *>(info);
    bool job = !strcmp(c->id, "job"), isTruck = !strcmp(c->id, "truck");
    if (job) onJob = c->attributes->name != NULL;
    if ((!job && !isTruck) || !c->attributes->name) return;
    std::string brand, model;
    for (auto a = c->attributes; a->name; ++a) {
        std::string n = a->name;
        std::string s = a->value.type == SCS_VALUE_TYPE_string ? a->value.value_string.value : "";
        if (job) {
            if (n == "cargo") cargo = s;
            else if (n == "source.city") src = s;
            else if (n == "destination.city") dst = s;
            else if (n == "job.market") market = s;
            else if (n == "planned_distance.km") planned = (long long)value(a);
            else if (n == "income") income = (long long)value(a);
        } else if (n == "brand") brand = s;
        else if (n == "name") model = s;
    }
    if (isTruck) truck = brand + " " + model;
}

SCSAPI_VOID on_gameplay(const scs_event_t, const void *const info, const scs_context_t) {
    auto e = static_cast<const scs_telemetry_gameplay_event_t *>(info);
    bool done = !strcmp(e->id, "job.delivered");
    if (!done && strcmp(e->id, "job.cancelled")) return;
    double km = 0, damage = 0, revenue = 0;
    for (auto a = e->attributes; a->name; ++a) {
        if (!strcmp(a->name, "distance.km")) km = value(a);
        if (!strcmp(a->name, "cargo.damage")) damage = value(a) * 100;
        if (!strcmp(a->name, "revenue")) revenue = value(a);
    }
    emit("trip", std::string(",\"status\":\"") + (done ? "Доставлено" : "Скасовано") + "\",\"km\":" + num(km) +
        ",\"damage\":" + num(damage) + ",\"revenue\":" + num(revenue) +
        ",\"id\":\"" + std::to_string(GetTickCount64()) + "-" + num(odo) + "\"");
}

SCSAPI_VOID on_state(const scs_event_t event, const void *const, const scs_context_t) {
    if (event == SCS_TELEMETRY_EVENT_paused) paused = true;
    if (event == SCS_TELEMETRY_EVENT_started) paused = false;
    if (GetTickCount() - last < 1000) return;
    last = GetTickCount();
    emit("live", ",\"speed\":" + num(speed * 3.6) + ",\"odometer\":" + num(odo) + ",\"fuel\":" + num(fuel) +
        ",\"paused\":" + (paused ? "true" : "false") +
        ",\"peak\":" + num(peak * 3.6) + ",\"job\":" + (onJob ? "true" : "false"));
    peak = 0;
}

SCSAPI_VOID on_float(const scs_string_t, const scs_u32_t, const scs_value_t *const v, const scs_context_t ctx) {
    if (v) *static_cast<float *>(ctx) = v->value_float.value;
    if (ctx == &speed && !paused) { float s = speed < 0 ? -speed : speed; if (s > peak) peak = s; }
}

SCSAPI_RESULT scs_telemetry_init(const scs_u32_t version, const scs_telemetry_init_params_t *const params) {
    if (version < SCS_TELEMETRY_VERSION_1_01) return SCS_RESULT_unsupported;
    auto p = static_cast<const scs_telemetry_init_params_v101_t *>(params);
    game = strcmp(p->common.game_id, "ats") ? "ETS2" : "ATS";
    WSADATA w; WSAStartup(MAKEWORD(2, 2), &w);
    sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    addr.sin_family = AF_INET; addr.sin_port = htons(25678); addr.sin_addr.s_addr = inet_addr("127.0.0.1");
    p->register_for_event(SCS_TELEMETRY_EVENT_configuration, on_config, NULL);
    p->register_for_event(SCS_TELEMETRY_EVENT_gameplay, on_gameplay, NULL);
    p->register_for_event(SCS_TELEMETRY_EVENT_paused, on_state, NULL);
    p->register_for_event(SCS_TELEMETRY_EVENT_started, on_state, NULL);
    p->register_for_event(SCS_TELEMETRY_EVENT_frame_end, on_state, NULL);
    const char *names[] = {"truck.speed", "truck.odometer", "truck.fuel.amount"};
    float *targets[] = {&speed, &odo, &fuel};
    for (int i = 0; i < 3; ++i)
        p->register_for_channel(names[i], SCS_U32_NIL, SCS_VALUE_TYPE_float, SCS_TELEMETRY_CHANNEL_FLAG_none, on_float, targets[i]);
    return SCS_RESULT_ok;
}

SCSAPI_VOID scs_telemetry_shutdown(void) {
    closesocket(sock);
    WSACleanup();
}
