// Quant internship scraper (C++). One-shot, clock/catch-up scheduling.
//
// Default behavior: run only if the configured interval has elapsed since the
// last successful scrape (tracked in <data>/last_run). launchd invokes this at
// login, on wake, and periodically; the "due" gate makes missed intervals catch
// up without a resident process. Use --once to force a run, --status to inspect.

#include <cstdlib>
#include <ctime>
#include <fstream>
#include <iostream>
#include <set>
#include <string>
#include <sys/stat.h>
#include <vector>

#include "config.hpp"
#include "filters.hpp"
#include "notify.hpp"
#include "render.hpp"
#include "sources.hpp"
#include "store.hpp"
#include "util.hpp"

using nlohmann::json;

namespace {

struct Args {
    std::string config = "config.json";
    std::string data = "data";
    std::string output = "output";
    bool once = false;      // force a run regardless of the clock
    bool status = false;    // print schedule status and exit
    bool verbose = false;
};

Args parse_args(int argc, char** argv) {
    Args a;
    for (int i = 1; i < argc; ++i) {
        std::string s = argv[i];
        auto next = [&]() { return (i + 1 < argc) ? std::string(argv[++i]) : std::string(); };
        if (s == "--config") a.config = next();
        else if (s == "--data") a.data = next();
        else if (s == "--output") a.output = next();
        else if (s == "--once" || s == "--force") a.once = true;
        else if (s == "--status") a.status = true;
        else if (s == "-v" || s == "--verbose") a.verbose = true;
        else if (s == "-h" || s == "--help") {
            std::cout << "usage: quantscraper [--config F] [--data D] [--output O] "
                         "[--once] [--status] [-v]\n";
            std::exit(0);
        }
    }
    return a;
}

void ensure_dir(const std::string& p) { ::mkdir(p.c_str(), 0755); }

std::time_t read_last_run(const std::string& data_dir) {
    std::ifstream f(data_dir + "/last_run");
    long long t = 0;
    if (f >> t) return (std::time_t)t;
    return 0;
}

void write_last_run(const std::string& data_dir, std::time_t t) {
    std::ofstream f(data_dir + "/last_run");
    f << (long long)t << "\n";
}

void log(bool on, const std::string& msg) {
    if (on) std::cerr << msg << "\n";
}

}  // namespace

int main(int argc, char** argv) {
    Args args = parse_args(argc, argv);
    curl_global_init(CURL_GLOBAL_DEFAULT);

    Config cfg;
    try {
        cfg = load_config(args.config);
    } catch (const std::exception& e) {
        std::cerr << "config error: " << e.what() << "\n";
        curl_global_cleanup();
        return 2;
    }

    ensure_dir(args.data);
    ensure_dir(args.output);

    std::time_t now = std::time(nullptr);
    std::time_t last = read_last_run(args.data);
    long elapsed = last ? (long)(now - last) : -1;
    bool due = args.once || last == 0 || elapsed >= cfg.interval_seconds();

    if (args.status) {
        std::cout << "last_run:  " << (last ? util::human_utc(last) : "never") << "\n";
        std::cout << "interval:  " << cfg.interval_minutes << " min\n";
        std::cout << "elapsed:   " << (elapsed < 0 ? "n/a" : std::to_string(elapsed / 60) + " min") << "\n";
        std::cout << "due now:   " << (due ? "yes" : "no") << "\n";
        curl_global_cleanup();
        return 0;
    }

    if (!due) {
        log(args.verbose, "not due (elapsed " + std::to_string(elapsed / 60) + " min < " +
                              std::to_string(cfg.interval_minutes) + " min); exiting");
        curl_global_cleanup();
        return 0;
    }

    Store store(args.data);
    std::set<std::string> new_fps;
    std::vector<json> source_status;
    std::vector<Qual> quals = normalize_qualifications(cfg.qualifications);

    for (const auto& sc : cfg.sources) {
        std::string error;
        int n_seen = 0, n_new = 0;
        try {
            std::vector<Listing> raw = sources::fetch(sc);
            std::vector<Listing> listings =
                filter_source(raw, sc.options, cfg.keywords_any, cfg.target_years);
            n_seen = (int)listings.size();
            std::vector<std::string> fresh = store.upsert(listings);
            n_new = (int)fresh.size();
            std::set<std::string> present;
            for (const auto& l : listings) present.insert(l.fingerprint);
            store.mark_missing(sc.name, present);
            for (const auto& fp : fresh) new_fps.insert(fp);
            log(true, "source " + sc.name + " seen=" + std::to_string(n_seen) +
                          " new=" + std::to_string(n_new));
        } catch (const std::exception& e) {
            error = e.what();
            log(true, "source " + sc.name + " FAILED: " + error);
        }
        store.record_run(sc.name, n_seen, n_new, error);
        source_status.push_back(
            {{"source_name", sc.name}, {"n_seen", n_seen}, {"n_new", n_new}, {"error", error}});
    }

    store.save();
    render::write(args.output, store, new_fps, source_status, quals);
    write_last_run(args.data, now);
    log(true, "wrote " + args.output + "/index.html (" + std::to_string(new_fps.size()) + " new)");

    if (!new_fps.empty() && cfg.notify) {
        std::string msg = std::to_string(new_fps.size()) + " new quant intern listing" +
                          (new_fps.size() == 1 ? "" : "s") + " found";
        notify::desktop(msg);
        if (!cfg.sms_number.empty() && !notify::text(cfg.sms_number, "Quant scraper: " + msg))
            log(true, "SMS to " + cfg.sms_number + " failed (Messages signed in? permission granted?)");
    }

    curl_global_cleanup();
    return 0;
}
