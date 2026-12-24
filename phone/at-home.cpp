// Runs a program only while this Mac is on its home network, and stops it everywhere else.
//   at-home FILE PROGRAM...   FILE holds the hardware address of the home router
//   at-home FILE              only checks: succeeds if this is home
//   at-home                   prints the hardware address of the router in use
// It goes by the router because macOS only gives apps the Wi-Fi name if they may see your location.
// Being on another network as well as at home counts as away.
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <set>
#include <string>
#include <os/log.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
#include <SystemConfiguration/SystemConfiguration.h>

extern char **environ;
using Routers = std::set<std::string>;

static const char *pretend = getenv("M2026_NETWORKS");      // for tests: a file to read them from
static SCDynamicStoreRef store;
static const CFStringRef networks = CFSTR("State:/Network/Service/[^/]+/IPv4");
static char **arguments;
static pid_t program = 0;
static bool stopping = false;

static Routers readFile(const char *path) {
    std::ifstream file(path);
    Routers found;
    for (std::string router; file >> router;) found.insert(router);
    return found;
}

static Routers inUse() {
    if (pretend) return readFile(pretend);
    Routers found;
    CFArrayRef keys = SCDynamicStoreCopyKeyList(store, networks);
    for (CFIndex i = 0; keys && i < CFArrayGetCount(keys); i++) {
        CFPropertyListRef about = SCDynamicStoreCopyValue(store, (CFStringRef)CFArrayGetValueAtIndex(keys, i));
        if (!about) continue;
        if (CFGetTypeID(about) == CFDictionaryGetTypeID()) {
            CFTypeRef router = CFDictionaryGetValue((CFDictionaryRef)about, CFSTR("ARPResolvedHardwareAddress"));
            char text[64];
            if (router && CFGetTypeID(router) == CFStringGetTypeID() &&
                CFStringGetCString((CFStringRef)router, text, sizeof text, kCFStringEncodingUTF8))
                found.insert(text);
        }
        CFRelease(about);
    }
    if (keys) CFRelease(keys);
    return found;
}

static bool atHome() {
    Routers home = readFile(arguments[1]);
    return !home.empty() && inUse() == home;
}

static void check() {
    bool home = atHome();
    if (home && !program) {
        posix_spawnattr_t attributes;                       // the program gets normal signals again
        sigset_t signals;
        sigemptyset(&signals);
        sigaddset(&signals, SIGTERM);
        sigaddset(&signals, SIGINT);
        posix_spawnattr_init(&attributes);
        posix_spawnattr_setsigdefault(&attributes, &signals);
        posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETSIGDEF);
        if (posix_spawn(&program, arguments[2], nullptr, &attributes, arguments + 2, environ) != 0) exit(1);
        posix_spawnattr_destroy(&attributes);
        os_log(OS_LOG_DEFAULT, "at-home: on the home network, started");
    } else if (!home && program && !stopping) {
        os_log(OS_LOG_DEFAULT, "at-home: not on the home network, stopped");
        stopping = true;
        kill(program, SIGTERM);
        pid_t old = program;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            if (program == old) kill(old, SIGKILL);
        });
    }
}

static void ended() {
    int status;
    if (!program || waitpid(program, &status, WNOHANG) != program) return;
    program = 0;
    if (!stopping) exit(1);                                 // it failed; launchd starts all of this again
    stopping = false;
    check();                                                // back home in the meantime?
}

static void quit() {
    if (program) {
        kill(program, SIGTERM);
        for (int i = 0; i < 20 && waitpid(program, nullptr, WNOHANG) == 0; i++) usleep(100000);
        kill(program, SIGKILL);
    }
    exit(0);
}

static void on(int number, void (*action)()) {
    if (number != SIGCHLD) signal(number, SIG_IGN);
    dispatch_source_t source = dispatch_source_create(DISPATCH_SOURCE_TYPE_SIGNAL, number, 0, dispatch_get_main_queue());
    dispatch_source_set_event_handler(source, ^{ action(); });
    dispatch_resume(source);
}

int main(int argc, char **argv) {
    arguments = argv;
    store = SCDynamicStoreCreate(nullptr, CFSTR("at-home"),
                                 [](SCDynamicStoreRef, CFArrayRef, void *) { check(); }, nullptr);
    if (!store) return 1;
    if (argc == 1) {
        for (const std::string &router : inUse()) puts(router.c_str());
        return 0;
    }
    if (argc == 2) return atHome() ? 0 : 1;

    on(SIGTERM, quit);
    on(SIGINT, quit);
    on(SIGCHLD, ended);
    // macOS says when a network changes; the timer is a safety net
    CFArrayRef patterns = CFArrayCreate(nullptr, (const void **)&networks, 1, &kCFTypeArrayCallBacks);
    SCDynamicStoreSetNotificationKeys(store, nullptr, patterns);
    SCDynamicStoreSetDispatchQueue(store, dispatch_get_main_queue());
    uint64_t every = (pretend ? 1 : 30) * NSEC_PER_SEC;
    dispatch_source_t timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, dispatch_get_main_queue());
    dispatch_source_set_timer(timer, DISPATCH_TIME_NOW, every, every / 5);
    dispatch_source_set_event_handler(timer, ^{ check(); });
    dispatch_resume(timer);
    dispatch_main();
}
