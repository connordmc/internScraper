// Filtering (per-source modes) + qualification warning scanning.
#pragma once

#include <map>
#include <string>
#include <vector>

#include "../third_party/json.hpp"
#include "model.hpp"
#include "util.hpp"

using nlohmann::json;

inline std::string listing_hay(const Listing& l) {
    return util::norm_text(l.company + " " + l.title + " " + l.location + " " + l.raw_snippet);
}

inline bool listing_matches(const Listing& l, const std::vector<std::string>& keywords_any,
                            const std::vector<std::string>& target_years) {
    std::string hay = listing_hay(l);
    if (!keywords_any.empty()) {
        bool ok = false;
        for (const auto& k : keywords_any)
            if (util::contains(hay, util::norm_text(k))) { ok = true; break; }
        if (!ok) return false;
    }
    if (!target_years.empty()) {
        bool ok = false;
        for (const auto& y : target_years)
            if (util::contains(hay, util::norm_text(y))) { ok = true; break; }
        if (!ok) return false;
    }
    return true;
}

// ---- internship detection -------------------------------------------------

inline const std::vector<std::string>& internship_indicators() {
    static const std::vector<std::string> v = {
        "intern", "internship", "co-op", "coop", "co op", "summer analyst",
        "summer associate", "summer program", "summer 20", "summer intern",
        "undergraduate", "student program", "university program", "campus",
        "early career", "new grad", "new graduate", "placement", "trainee",
        "apprentice", "working student", "summer"};
    return v;
}

inline bool is_internship(const Listing& l) {
    std::string hay = listing_hay(l);
    for (const auto& ind : internship_indicators())
        if (util::contains(hay, ind)) return true;
    return false;
}

// ---- per-source filter mode ----------------------------------------------

inline std::vector<std::string> jstr_array(const json& o, const std::string& key,
                                           const std::vector<std::string>& def) {
    if (o.contains(key) && o[key].is_array()) {
        std::vector<std::string> out;
        for (auto& v : o[key])
            if (v.is_string()) out.push_back(v.get<std::string>());
        return out;
    }
    return def;
}

inline std::vector<Listing> filter_source(const std::vector<Listing>& in, const json& options,
                                          const std::vector<std::string>& global_keywords,
                                          const std::vector<std::string>& global_years) {
    std::string mode = "global";
    if (options.contains("filter") && options["filter"].is_string())
        mode = util::to_lower(options["filter"].get<std::string>());

    if (mode == "all" || mode == "none") return in;

    std::vector<Listing> out;
    if (mode == "internship") {
        for (const auto& l : in)
            if (is_internship(l)) out.push_back(l);
        return out;
    }
    std::vector<std::string> keywords = jstr_array(options, "keywords_any", global_keywords);
    std::vector<std::string> years = jstr_array(options, "target_years", global_years);
    for (const auto& l : in)
        if (listing_matches(l, keywords, years)) out.push_back(l);
    return out;
}

// ---- qualifications -------------------------------------------------------

struct Qual {
    bool have = true;
    std::vector<std::string> keywords;
    std::string label;
};

inline const std::map<std::string, std::vector<std::string>>& default_qual_keywords() {
    static const std::map<std::string, std::vector<std::string>> m = {
        {"phd", {"phd", "ph.d", "ph. d", "d.phil", "doctoral", "doctorate",
                 "phd candidate", "phd student", "phd-level", "pursuing a phd",
                 "enrolled in a phd"}},
        {"masters", {"master's", "masters", "m.s.", "ms/phd", "graduate degree"}},
        {"clearance", {"security clearance", "ts/sci", "active clearance",
                       "secret clearance", "top secret"}},
        {"citizenship", {"u.s. citizen", "us citizen", "citizenship required",
                         "must be a u.s. citizen", "u.s. person", "green card"}}};
    return m;
}

inline std::string qual_label(const std::string& key, const std::string& orig) {
    static const std::map<std::string, std::string> labels = {
        {"phd", "PhD"}, {"masters", "Master's"}, {"clearance", "Security clearance"},
        {"citizenship", "US citizenship / work authorization"}};
    auto it = labels.find(key);
    if (it != labels.end()) return it->second;
    std::string s = util::replace_all(orig, "_", " ");
    if (!s.empty()) s[0] = std::toupper((unsigned char)s[0]);
    return s;
}

inline bool falsey(const std::string& s) {
    std::string v = util::to_lower(util::trim(s));
    return v == "no" || v == "false" || v == "n" || v == "0" || v == "none" || v.empty();
}

inline std::vector<Qual> normalize_qualifications(const json& raw) {
    std::vector<Qual> quals;
    if (!raw.is_object()) return quals;
    for (auto& [name, val] : raw.items()) {
        Qual q;
        std::vector<std::string> keywords;
        bool has_kw = false;
        if (val.is_boolean()) {
            q.have = val.get<bool>();
        } else if (val.is_string()) {
            q.have = !falsey(val.get<std::string>());
        } else if (val.is_object()) {
            if (val.contains("have")) {
                if (val["have"].is_string()) q.have = !falsey(val["have"].get<std::string>());
                else q.have = val["have"].get<bool>();
            }
            if (val.contains("keywords") && val["keywords"].is_array()) {
                for (auto& k : val["keywords"]) if (k.is_string()) keywords.push_back(k.get<std::string>());
                has_kw = true;
            }
        }
        std::string key = util::to_lower(util::trim(name));
        if (!has_kw) {
            auto it = default_qual_keywords().find(key);
            keywords = (it != default_qual_keywords().end()) ? it->second : std::vector<std::string>{};
        }
        q.keywords = keywords;
        q.label = qual_label(key, name);
        quals.push_back(q);
    }
    return quals;
}

inline std::vector<std::string> scan_qualifications(const std::string& text,
                                                    const std::vector<Qual>& quals) {
    std::string low = util::norm_text(text);
    std::vector<std::string> warnings;
    for (const auto& q : quals) {
        if (q.have || q.keywords.empty()) continue;
        for (const auto& k : q.keywords)
            if (util::contains(low, util::norm_text(k))) { warnings.push_back("May require " + q.label); break; }
    }
    return warnings;
}
