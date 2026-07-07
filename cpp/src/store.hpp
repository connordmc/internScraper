// File-based memory (data/seen.json). Lightweight replacement for SQLite.
#pragma once

#include <fstream>
#include <set>
#include <string>
#include <vector>

#include "../third_party/json.hpp"
#include "model.hpp"
#include "util.hpp"

using nlohmann::json;

struct RunInfo {
    std::string source_name;
    std::string ts;
    int n_seen = 0;
    int n_new = 0;
    std::string error;
};

class Store {
public:
    explicit Store(const std::string& data_dir) : dir_(data_dir) {
        path_ = dir_ + "/seen.json";
        std::ifstream f(path_);
        if (f) {
            try {
                f >> db_;
            } catch (...) {
                db_ = json::object();
            }
        }
        if (!db_.contains("listings") || !db_["listings"].is_object()) db_["listings"] = json::object();
        if (!db_.contains("runs") || !db_["runs"].is_object()) db_["runs"] = json::object();
    }

    // Insert/update; return fingerprints not seen before.
    std::vector<std::string> upsert(const std::vector<Listing>& listings) {
        std::string now = util::now_iso();
        std::vector<std::string> fresh;
        for (const auto& l : listings) {
            auto& L = db_["listings"];
            if (L.contains(l.fingerprint)) {
                L[l.fingerprint]["last_seen"] = now;
                L[l.fingerprint]["active"] = true;
            } else {
                L[l.fingerprint] = {
                    {"fingerprint", l.fingerprint}, {"company", l.company},
                    {"title", l.title},             {"apply_url", l.apply_url},
                    {"location", l.location},       {"posted_date", l.posted_date},
                    {"source_name", l.source_name}, {"first_seen", now},
                    {"last_seen", now},             {"active", true},
                    {"raw_snippet", l.raw_snippet}};
                fresh.push_back(l.fingerprint);
            }
        }
        return fresh;
    }

    // Deactivate active listings from a source not present this cycle.
    int mark_missing(const std::string& source_name, const std::set<std::string>& present) {
        int n = 0;
        for (auto& [fp, row] : db_["listings"].items()) {
            if (row.value("source_name", "") == source_name && row.value("active", true) &&
                !present.count(fp)) {
                row["active"] = false;
                ++n;
            }
        }
        return n;
    }

    void record_run(const std::string& source, int n_seen, int n_new, const std::string& error) {
        db_["runs"][source] = {{"source_name", source}, {"ts", util::now_iso()},
                               {"n_seen", n_seen},       {"n_new", n_new},
                               {"error", error}};
    }

    std::vector<json> all_listings(bool active_only) const {
        std::vector<json> out;
        for (auto& [fp, row] : db_["listings"].items()) {
            if (active_only && !row.value("active", true)) continue;
            out.push_back(row);
        }
        std::sort(out.begin(), out.end(), [](const json& a, const json& b) {
            std::string ca = util::to_lower(a.value("company", "")), cb = util::to_lower(b.value("company", ""));
            if (ca != cb) return ca < cb;
            return a.value("title", "") < b.value("title", "");
        });
        return out;
    }

    std::vector<json> latest_runs() const {
        std::vector<json> out;
        for (auto& [k, v] : db_["runs"].items()) out.push_back(v);
        std::sort(out.begin(), out.end(), [](const json& a, const json& b) {
            return a.value("source_name", "") < b.value("source_name", "");
        });
        return out;
    }

    void save() const {
        std::ofstream f(path_);
        f << db_.dump(2);
    }

private:
    std::string dir_;
    std::string path_;
    json db_ = json::object();
};
