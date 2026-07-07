// macOS notifications: desktop banner + iMessage/SMS via osascript.
#pragma once

#include <string>

#include <sys/wait.h>
#include <unistd.h>

#include "util.hpp"

namespace notify {

// AppleScript string escaping (backslash, then double-quote).
inline std::string esc(const std::string& s) {
    return util::replace_all(util::replace_all(s, "\\", "\\\\"), "\"", "\\\"");
}

// Run `osascript -e <script>` without a shell (no injection risk). false on failure.
inline bool run_osascript(const std::string& script) {
    pid_t pid = fork();
    if (pid < 0) return false;
    if (pid == 0) {
        // Silence child stdout/stderr, then exec.
        execlp("osascript", "osascript", "-e", script.c_str(), (char*)nullptr);
        _exit(127);
    }
    int status = 0;
    if (waitpid(pid, &status, 0) < 0) return false;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

inline bool desktop(const std::string& message, const std::string& title = "Quant Intern Scraper") {
    std::string script = "display notification \"" + esc(message) + "\" with title \"" + esc(title) + "\"";
    return run_osascript(script);
}

inline bool text(const std::string& number, const std::string& message) {
    if (number.empty()) return false;
    std::string script =
        "tell application \"Messages\"\n"
        "    set targetService to 1st account whose service type = iMessage\n"
        "    set targetBuddy to participant \"" + esc(number) + "\" of targetService\n"
        "    send \"" + esc(message) + "\" to targetBuddy\n"
        "end tell";
    return run_osascript(script);
}

}  // namespace notify
