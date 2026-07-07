// Load and validate config.json (same schema as the Python version).
#pragma once

#include <fstream>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

#include "../third_party/json.hpp"
#include "util.hpp"

using nlohmann::json;

struct SourceConfig {
    std::string name;
    std::string type;
    json options;  // remaining keys (repo, url, engine, query, ...)
};

struct Config {
    int interval_minutes = 360;
    std::vector<std::string> keywords_any;
    std::vector<std::string> target_years;
    bool notify = true;
    std::string sms_number;
    json qualifications = json::object();  // raw; normalized by filters.hpp
    std::vector<SourceConfig> sources;

    long interval_seconds() const {
        return (long)std::max(1, interval_minutes) * 60;
    }
};

inline Config load_config(const std::string& path) {
    std::ifstream f(path);
    if (!f) throw std::runtime_error("config file not found: " + path);
    json raw;
    try {
        f >> raw;
    } catch (const std::exception& e) {
        throw std::runtime_error(std::string("config.json is not valid JSON: ") + e.what());
    }
    if (!raw.is_object()) throw std::runtime_error("config.json must be a JSON object");

    static const std::set<std::string> known = {
        "github_awesome", "github_repo", "github_search", "website"};

    Config c;
    c.interval_minutes = raw.value("interval_minutes", 360);
    c.notify = raw.value("notify", true);
    c.sms_number = util::trim(raw.value("sms_number", std::string("")));
    if (raw.contains("qualifications") && raw["qualifications"].is_object())
        c.qualifications = raw["qualifications"];
    for (auto& k : raw.value("keywords_any", json::array())) c.keywords_any.push_back(k.get<std::string>());
    for (auto& y : raw.value("target_years", json::array())) c.target_years.push_back(y.get<std::string>());

    if (!raw.contains("sources") || !raw["sources"].is_array() || raw["sources"].empty())
        throw std::runtime_error("config.json must define a non-empty 'sources' list");

    std::set<std::string> seen_names;
    int i = 0;
    for (auto& item : raw["sources"]) {
        if (!item.is_object()) throw std::runtime_error("sources[" + std::to_string(i) + "] must be an object");
        SourceConfig sc;
        sc.name = item.value("name", std::string(""));
        sc.type = item.value("type", std::string(""));
        if (sc.name.empty()) throw std::runtime_error("sources[" + std::to_string(i) + "] is missing 'name'");
        if (!known.count(sc.type))
            throw std::runtime_error("sources[" + std::to_string(i) + "] ('" + sc.name +
                                     "') has unknown type '" + sc.type + "'");
        if (seen_names.count(sc.name)) throw std::runtime_error("duplicate source name: " + sc.name);
        seen_names.insert(sc.name);
        sc.options = item;
        sc.options.erase("name");
        sc.options.erase("type");
        c.sources.push_back(std::move(sc));
        ++i;
    }
    return c;
}
