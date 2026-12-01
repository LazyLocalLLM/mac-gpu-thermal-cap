// Unprivileged sensor sampler for Apple Silicon. Read-only.
// Each period prints one JSON line: wall time, macOS thermal pressure level, GPU state residency for the
// applied states (GPUPH), the boost controller (BSTGPUPH) and the thermal manager's cap (GPU_CLTM),
// GPU throttle and thermal counters, power-management reduction states, the GPU energy counter,
// HID temperature sensors, and on every fourth line AppleSMC fan, power and temperature keys.
// Build: clang -O2 -o sensors sensors.c -framework CoreFoundation -framework IOKit -lIOReport
#include <CoreFoundation/CoreFoundation.h>
#include <notify.h>
#include <IOKit/IOKitLib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>

typedef struct IOReportSubscription *IOReportSubscriptionRef;
extern CFDictionaryRef IOReportCopyChannelsInGroup(CFStringRef group, CFStringRef subgroup, uint64_t a, uint64_t b, uint64_t c);
extern void IOReportMergeChannels(CFDictionaryRef a, CFDictionaryRef b, CFTypeRef unused);
extern IOReportSubscriptionRef IOReportCreateSubscription(void *a, CFMutableDictionaryRef desired, CFMutableDictionaryRef *subbed, uint64_t channel_id, CFTypeRef b);
extern CFDictionaryRef IOReportCreateSamples(IOReportSubscriptionRef sub, CFMutableDictionaryRef subbed, CFTypeRef a);
extern CFDictionaryRef IOReportCreateSamplesDelta(CFDictionaryRef prev, CFDictionaryRef cur, CFTypeRef a);
extern CFStringRef IOReportChannelGetGroup(CFDictionaryRef ch);
extern CFStringRef IOReportChannelGetSubGroup(CFDictionaryRef ch);
extern CFStringRef IOReportChannelGetChannelName(CFDictionaryRef ch);
extern CFStringRef IOReportChannelGetUnitLabel(CFDictionaryRef ch);
extern int32_t IOReportStateGetCount(CFDictionaryRef ch);
extern CFStringRef IOReportStateGetNameForIndex(CFDictionaryRef ch, int32_t i);
extern int64_t IOReportStateGetResidency(CFDictionaryRef ch, int32_t i);
extern int64_t IOReportSimpleGetIntegerValue(CFDictionaryRef ch, int32_t i);
extern int32_t IOReportChannelGetFormat(CFDictionaryRef ch);

typedef struct __IOHIDEvent *IOHIDEventRef;
typedef struct __IOHIDServiceClient *IOHIDServiceClientRef;
typedef struct __IOHIDEventSystemClient *IOHIDEventSystemClientRef;
extern IOHIDEventSystemClientRef IOHIDEventSystemClientCreate(CFAllocatorRef allocator);
extern int IOHIDEventSystemClientSetMatching(IOHIDEventSystemClientRef client, CFDictionaryRef match);
extern CFArrayRef IOHIDEventSystemClientCopyServices(IOHIDEventSystemClientRef client);
extern IOHIDEventRef IOHIDServiceClientCopyEvent(IOHIDServiceClientRef sc, int64_t type, int32_t options, int64_t timestamp);
extern CFTypeRef IOHIDServiceClientCopyProperty(IOHIDServiceClientRef service, CFStringRef property);
extern double IOHIDEventGetFloatValue(IOHIDEventRef event, int32_t field);
#define HID_TEMPERATURE 15

static void cstr(CFStringRef s, char *out, size_t n) {
    out[0] = 0;
    if (s) CFStringGetCString(s, out, n, kCFStringEncodingUTF8);
    for (char *p = out; *p; p++) if (*p == '"' || *p == '\\') *p = '_';
}

static double now(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}


// AppleSMC, read-only: every float key that starts with T, P or F (temperatures, power rails, fans).
typedef struct { char major, minor, build, reserved[1]; UInt16 release; } smc_vers_t;
typedef struct { UInt16 version, length; UInt32 cpuPLimit, gpuPLimit, memPLimit; } smc_plimit_t;
typedef struct { UInt32 dataSize, dataType; char dataAttributes; } smc_keyinfo_t;
typedef struct { UInt32 key; smc_vers_t vers; smc_plimit_t pLimitData; smc_keyinfo_t keyInfo; char result, status, data8; UInt32 data32; char bytes[32]; } smc_t;
static io_connect_t smc_conn;
static UInt32 smc_keys[4096];
static int smc_count;
static int smc_call(smc_t *in, smc_t *out) { size_t n = sizeof(smc_t); return IOConnectCallStructMethod(smc_conn, 2, in, sizeof(smc_t), out, &n); }
static void smc_init(void) {
    io_service_t s = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("AppleSMC"));
    if (!s || IOServiceOpen(s, mach_task_self(), 0, &smc_conn) != 0) return;
    const UInt32 nkey = ('#' << 24) | ('K' << 16) | ('E' << 8) | 'Y', flt = ('f' << 24) | ('l' << 16) | ('t' << 8) | ' ';
    smc_t in, out;
    memset(&in, 0, sizeof in); memset(&out, 0, sizeof out);
    in.key = nkey; in.keyInfo.dataSize = 4; in.data8 = 5;
    if (smc_call(&in, &out) != 0) return;
    UInt32 total = ((unsigned char)out.bytes[0] << 24) | ((unsigned char)out.bytes[1] << 16) | ((unsigned char)out.bytes[2] << 8) | (unsigned char)out.bytes[3];
    for (UInt32 i = 0; i < total && smc_count < 4096; i++) {
        memset(&in, 0, sizeof in); memset(&out, 0, sizeof out);
        in.data8 = 8; in.data32 = i;
        if (smc_call(&in, &out) != 0) continue;
        UInt32 key = out.key;
        char first = (char)(key >> 24);
        if (first != 'T' && first != 'P' && first != 'F') continue;
        smc_t info; memset(&in, 0, sizeof in); memset(&info, 0, sizeof info);
        in.key = key; in.data8 = 9;
        if (smc_call(&in, &info) != 0 || info.result != 0 || info.keyInfo.dataType != flt) continue;
        smc_keys[smc_count++] = key;
    }
}
static void smc_print(void) {
    printf(",\"smc\":{");
    int first = 1;
    for (int i = 0; i < smc_count; i++) {
        smc_t in, out; memset(&in, 0, sizeof in); memset(&out, 0, sizeof out);
        in.key = smc_keys[i]; in.keyInfo.dataSize = 4; in.data8 = 5;
        if (smc_call(&in, &out) != 0 || out.result != 0) continue;
        float f; memcpy(&f, out.bytes, 4);
        UInt32 k = smc_keys[i];
        printf("%s\"%c%c%c%c\":%.2f", first ? "" : ",", (char)(k >> 24), (char)(k >> 16), (char)(k >> 8), (char)k, f);
        first = 0;
    }
    printf("}");
}

int main(int argc, char **argv) {
    double period = argc > 1 ? atof(argv[1]) : 1.0;
    int limit = argc > 2 ? atoi(argv[2]) : -1;
    setvbuf(stdout, NULL, _IOLBF, 0);

    // IOReport: the GPU energy counter, GPU state channels, throttle counters and power-management states.
    const char *wanted[][2] = {
        {"Energy Model", NULL},
        {"GPU Stats", "GPU Performance States"},
        {"GPU Stats", "GPU Boost Controller Performance States"},
        {"GPU Stats", "CLTM-induced GPU Performance States"},
        {"GPU Stats", "GPU Throttler Counters"},
        {"GPU Stats", "THM Counters"},
        {"GPU Stats", "Power Zone Filters"},
        {"GPU Stats", "UV Warn State"},
        {"PPM Stats", "CPMS Power Reduction"},
        {"PPM Stats", "CPMS Ferocity"},
        {"PPM Stats", "CPMS Lanes engagement"},
        {"PPM Stats", "Policy CPMS"},
        {"PPM Stats", "Droop Controller"},
    };
    CFMutableDictionaryRef chan = NULL;
    IOReportSubscriptionRef sub = NULL;
    CFMutableDictionaryRef subbed = NULL;
    int found = 0;
    for (size_t w = 0; w < sizeof wanted / sizeof wanted[0]; w++) {
        CFStringRef g = CFStringCreateWithCString(NULL, wanted[w][0], kCFStringEncodingUTF8);
        CFStringRef sg = wanted[w][1] ? CFStringCreateWithCString(NULL, wanted[w][1], kCFStringEncodingUTF8) : NULL;
        CFDictionaryRef got = IOReportCopyChannelsInGroup(g, sg, 0, 0, 0);
        if (!got) continue;
        found++;
        if (!chan) chan = CFDictionaryCreateMutableCopy(NULL, 0, got);
        else IOReportMergeChannels(chan, got, NULL);
    }
    if (chan) sub = IOReportCreateSubscription(NULL, chan, &subbed, 0, NULL);
    fprintf(stderr, "ioreport channel sets=%d subscription=%d\n", found, sub != NULL);

    // HID temperature sensors.
    int page = 0xff00, usage = 5;
    CFNumberRef nums[2] = {CFNumberCreate(NULL, kCFNumberIntType, &page), CFNumberCreate(NULL, kCFNumberIntType, &usage)};
    CFStringRef keys[2] = {CFSTR("PrimaryUsagePage"), CFSTR("PrimaryUsage")};
    CFDictionaryRef match = CFDictionaryCreate(NULL, (const void **)keys, (const void **)nums, 2,
                                               &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    IOHIDEventSystemClientRef hid = IOHIDEventSystemClientCreate(kCFAllocatorDefault);
    CFArrayRef services = NULL;
    if (hid) {
        IOHIDEventSystemClientSetMatching(hid, match);
        services = IOHIDEventSystemClientCopyServices(hid);
    }
    fprintf(stderr, "hid temperature services=%ld\n", services ? (long)CFArrayGetCount(services) : 0L);
    smc_init();
    int pressure_token = 0;
    int have_pressure = notify_register_check("com.apple.system.thermalpressurelevel", &pressure_token) == NOTIFY_STATUS_OK;
    fprintf(stderr, "smc float keys=%d\n", smc_count);

    CFDictionaryRef prev = sub ? IOReportCreateSamples(sub, subbed, NULL) : NULL;
    double tprev = now();
    for (int n = 0; limit < 0 || n < limit; n++) {
        usleep((useconds_t)(period * 1e6));
        double t = now();
        printf("{\"t\":%.3f,\"dt\":%.3f", t, t - tprev);
        if (have_pressure) {
            uint64_t level = 0;
            if (notify_get_state(pressure_token, &level) == NOTIFY_STATUS_OK) printf(",\"pressure\":%llu", (unsigned long long)level);
        }
        if (sub) {
            CFDictionaryRef cur = IOReportCreateSamples(sub, subbed, NULL);
            CFDictionaryRef delta = IOReportCreateSamplesDelta(prev, cur, NULL);
            CFArrayRef arr = delta ? CFDictionaryGetValue(delta, CFSTR("IOReportChannels")) : NULL;
            static char energy_json[65536], state_json[65536], counter_json[65536];
            energy_json[0] = state_json[0] = counter_json[0] = 0;
            size_t eo = 0, so = 0, co = 0;
            for (CFIndex i = 0; arr && i < CFArrayGetCount(arr); i++) {
                CFDictionaryRef ch = CFArrayGetValueAtIndex(arr, i);
                char group[96], subgroup[96], name[128], unit[32];
                cstr(IOReportChannelGetGroup(ch), group, sizeof group);
                cstr(IOReportChannelGetSubGroup(ch), subgroup, sizeof subgroup);
                cstr(IOReportChannelGetChannelName(ch), name, sizeof name);
                if (!strcmp(group, "Energy Model")) {
                    cstr(IOReportChannelGetUnitLabel(ch), unit, sizeof unit);
                    long long v = IOReportSimpleGetIntegerValue(ch, 0);
                    if (v != 0 && eo < sizeof energy_json - 256)
                        eo += snprintf(energy_json + eo, sizeof energy_json - eo, "%s\"%s [%s]\":%lld", eo ? "," : "", name, unit, v);
                } else if (IOReportChannelGetFormat(ch) == 2) {
                    // State channel: residency per state since the last sample. GPU channels keep their bare name.
                    char label[256];
                    if (!strcmp(group, "GPU Stats")) snprintf(label, sizeof label, "%s", name);
                    else snprintf(label, sizeof label, "%s/%s", subgroup, name);
                    int count = IOReportStateGetCount(ch);
                    if (so < sizeof state_json - 4096)
                        so += snprintf(state_json + so, sizeof state_json - so, "%s\"%s\":{", so ? "," : "", label);
                    int printed = 0;
                    for (int s = 0; s < count && so < sizeof state_json - 256; s++) {
                        long long r = (long long)IOReportStateGetResidency(ch, s);
                        if (r == 0) continue;
                        char sname[64];
                        cstr(IOReportStateGetNameForIndex(ch, s), sname, sizeof sname);
                        so += snprintf(state_json + so, sizeof state_json - so, "%s\"%s\":%lld", printed ? "," : "", sname, r);
                        printed = 1;
                    }
                    if (so < sizeof state_json - 8) so += snprintf(state_json + so, sizeof state_json - so, "}");
                } else if (IOReportChannelGetFormat(ch) == 1) {
                    // Simple counter: change since the last sample. Zeros are left out.
                    long long v = IOReportSimpleGetIntegerValue(ch, 0);
                    if (v != 0 && co < sizeof counter_json - 512)
                        co += snprintf(counter_json + co, sizeof counter_json - co, "%s\"%s/%s\":%lld", co ? "," : "", subgroup, name, v);
                }
            }
            printf(",\"energy\":{%s},\"gpu_states\":{%s},\"counters\":{%s}", energy_json, state_json, counter_json);
            if (delta) CFRelease(delta);
            if (prev) CFRelease(prev);
            prev = cur;
        }
        if (services) {
            printf(",\"temps\":{");
            int first = 1;
            for (CFIndex i = 0; i < CFArrayGetCount(services); i++) {
                IOHIDServiceClientRef sc = (IOHIDServiceClientRef)CFArrayGetValueAtIndex(services, i);
                IOHIDEventRef ev = IOHIDServiceClientCopyEvent(sc, HID_TEMPERATURE, 0, 0);
                if (!ev) continue;
                double v = IOHIDEventGetFloatValue(ev, HID_TEMPERATURE << 16);
                CFRelease((CFTypeRef)ev);
                CFTypeRef product = IOHIDServiceClientCopyProperty(sc, CFSTR("Product"));
                char name[128];
                cstr(product && CFGetTypeID(product) == CFStringGetTypeID() ? (CFStringRef)product : NULL, name, sizeof name);
                if (product) CFRelease(product);
                if (!name[0]) snprintf(name, sizeof name, "sensor%ld", (long)i);
                printf("%s\"%s#%ld\":%.2f", first ? "" : ",", name, (long)i, v);
                first = 0;
            }
            printf("}");
        }
        if (smc_count && n % 4 == 0) smc_print();
        printf("}\n");
        tprev = t;
    }
    return 0;
}
