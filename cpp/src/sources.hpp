// Source implementations: each returns raw (unfiltered) listings.
#pragma once

#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "../third_party/json.hpp"
#include "config.hpp"
#include "model.hpp"
#include "util.hpp"

using nlohmann::json;

namespace sources {

// ---- shared helpers -------------------------------------------------------

inline std::vector<std::string> github_headers() {
    std::vector<std::string> h = {"Accept: application/vnd.github+json",
                                  "X-GitHub-Api-Version: 2022-11-28"};
    if (const char* tok = std::getenv("GITHUB_TOKEN"))
        if (tok[0]) h.push_back(std::string("Authorization: Bearer ") + tok);
    return h;
}

inline std::string opt_str(const json& o, const std::string& key, const std::string& def = "") {
    if (o.contains(key) && o[key].is_string()) return o[key].get<std::string>();
    return def;
}

// Null-safe reads: API fields are frequently present-but-null (e.g. GitHub
// 'description'), which would make json::value() throw.
inline std::string jstr(const json& o, const std::string& key, const std::string& def = "") {
    if (o.contains(key) && o[key].is_string()) return o[key].get<std::string>();
    return def;
}
inline int jint(const json& o, const std::string& key, int def = 0) {
    if (o.contains(key) && o[key].is_number_integer()) return o[key].get<int>();
    return def;
}

inline Listing make(const std::string& source, const std::string& company, const std::string& title,
                    const std::string& url, const std::string& loc = "", const std::string& date = "",
                    const std::string& snippet = "") {
    Listing l;
    l.source_name = source;
    l.company = company;
    l.title = title;
    l.apply_url = url;
    l.location = loc;
    l.posted_date = date;
    l.raw_snippet = snippet;
    l.finalize();
    return l;
}

// First path segment of a board URL, e.g. .../optiver -> "optiver".
inline std::string board_token(const std::string& url) {
    std::string rest = url;
    size_t sep = rest.find("://");
    if (sep != std::string::npos) rest = rest.substr(sep + 3);
    size_t slash = rest.find('/');
    if (slash == std::string::npos) return "";
    std::stringstream ss(rest.substr(slash + 1));
    std::string seg;
    while (std::getline(ss, seg, '/'))
        if (!seg.empty()) return seg;
    return "";
}

inline std::string host_of(const std::string& url) {
    std::string rest = url;
    size_t sep = rest.find("://");
    if (sep != std::string::npos) rest = rest.substr(sep + 3);
    return util::to_lower(rest.substr(0, rest.find('/')));
}

// ---- github_awesome (markdown README table) ------------------------------

inline std::string cell_text(std::string cell) {
    cell = std::regex_replace(cell, std::regex(R"(\[([^\]]*)\]\(([^)]+)\))"), "$1");
    cell = std::regex_replace(cell, std::regex(R"(<[^>]+>)"), "");
    cell = util::trim(cell);
    while (!cell.empty() && cell.front() == '*') cell.erase(cell.begin());
    while (!cell.empty() && cell.back() == '*') cell.pop_back();
    return util::trim(cell);
}

inline std::string first_link(const std::string& cell) {
    std::smatch m;
    if (std::regex_search(cell, m, std::regex(R"(\[[^\]]*\]\(([^)]+)\))"))) return util::trim(m[1].str());
    if (std::regex_search(cell, m, std::regex(R"(<a[^>]+href=\"([^\"]+)\")", std::regex::icase)))
        return util::trim(m[1].str());
    return "";
}

inline std::vector<Listing> github_awesome(const std::string& name, const json& o) {
    std::string repo = opt_str(o, "repo");
    if (repo.empty()) throw std::runtime_error("github_awesome source missing 'repo'");
    std::string path = opt_str(o, "path", "README.md");
    std::vector<std::string> branches;
    std::string branch = opt_str(o, "branch");
    if (!branch.empty()) branches = {branch};
    else branches = {"main", "master"};

    std::string text;
    for (const auto& b : branches) {
        try {
            text = http::get("https://raw.githubusercontent.com/" + repo + "/" + b + "/" + path, github_headers());
            break;
        } catch (...) { /* try next branch */ }
    }
    if (text.empty()) throw std::runtime_error("could not fetch README for " + repo);

    std::vector<Listing> out;
    std::string last_company;
    std::stringstream ss(text);
    std::string line;
    std::regex sep_re(R"(^\|[\s:|-]+\|?$)");
    while (std::getline(ss, line)) {
        std::string s = util::trim(line);
        if (s.empty() || s[0] != '|') continue;
        if (std::regex_match(s, sep_re)) continue;
        std::string low = util::to_lower(s);
        if (low.rfind("| company", 0) == 0 || low.rfind("| name", 0) == 0) continue;

        // Split cells on '|', dropping leading/trailing empties.
        std::vector<std::string> cells;
        std::stringstream cs(s.substr(1));
        std::string cell;
        while (std::getline(cs, cell, '|')) cells.push_back(util::trim(cell));
        if (!cells.empty() && cells.back().empty()) cells.pop_back();
        if (cells.size() < 2) continue;

        std::string company = cell_text(cells[0]);
        if (company == "\xE2\x86\xB3" /*↳*/ || company.empty() || company == "->")
            company = last_company;
        else
            last_company = company;

        std::string title = cells.size() > 1 ? cell_text(cells[1]) : "";
        std::string location = cells.size() > 2 ? cell_text(cells[2]) : "";
        std::string apply;
        for (auto it = cells.rbegin(); it != cells.rend(); ++it) {
            apply = first_link(*it);
            if (!apply.empty()) break;
        }
        if (company.empty() || apply.empty()) continue;
        out.push_back(make(name, company, title.empty() ? "Internship" : title, apply, location, "", s));
    }
    return out;
}

// ---- github_repo (issues / releases) -------------------------------------

inline std::vector<Listing> github_repo(const std::string& name, const json& o) {
    std::string repo = opt_str(o, "repo");
    if (repo.empty()) throw std::runtime_error("github_repo source missing 'repo'");
    std::vector<std::string> watch;
    if (o.contains("watch") && o["watch"].is_array())
        for (auto& w : o["watch"]) watch.push_back(w.get<std::string>());
    else if (o.contains("watch") && o["watch"].is_string())
        watch.push_back(o["watch"].get<std::string>());
    else
        watch = {"issues"};

    std::vector<Listing> out;
    std::string base = "https://api.github.com/repos/" + repo;
    for (const auto& w : watch) {
        if (w == "issues") {
            std::string state = opt_str(o, "state", "open");
            json data = json::parse(http::get(base + "/issues?state=" + state + "&per_page=100", github_headers()));
            for (auto& it : data) {
                if (it.contains("pull_request")) continue;
                std::string date = jstr(it, "created_at");
                std::string body = jstr(it, "body");
                out.push_back(make(name, repo, jstr(it, "title", "Issue"), jstr(it, "html_url"), "",
                                   date.substr(0, 10), body.substr(0, std::min<size_t>(500, body.size()))));
            }
        } else if (w == "releases") {
            json data = json::parse(http::get(base + "/releases?per_page=100", github_headers()));
            for (auto& it : data) {
                std::string title = jstr(it, "name");
                if (title.empty()) title = jstr(it, "tag_name", "Release");
                std::string date = jstr(it, "published_at");
                out.push_back(make(name, repo, title, jstr(it, "html_url"), "", date.substr(0, 10)));
            }
        }
    }
    return out;
}

// ---- github_search --------------------------------------------------------

inline std::vector<Listing> github_search(const std::string& name, const json& o) {
    std::string query = opt_str(o, "query");
    if (query.empty()) throw std::runtime_error("github_search source missing 'query'");
    std::string kind = opt_str(o, "search_kind", "repositories");
    if (kind != "repositories" && kind != "code")
        throw std::runtime_error("search_kind must be 'repositories' or 'code'");
    int per_page = o.value("per_page", 30);

    std::string url = "https://api.github.com/search/" + kind + "?q=" + http::url_escape(query) +
                      "&per_page=" + std::to_string(per_page) + "&sort=updated&order=desc";
    json data = json::parse(http::get(url, github_headers()));
    std::vector<Listing> out;
    for (auto& it : data.value("items", json::array())) {
        if (kind == "repositories") {
            std::string desc = jstr(it, "description");
            std::string title = desc.empty() ? jstr(it, "name", "Repository") : desc;
            std::string date = jstr(it, "updated_at");
            out.push_back(make(name, jstr(it, "full_name"), title, jstr(it, "html_url"), "",
                               date.substr(0, 10), desc));
        } else {
            std::string full = it.contains("repository") ? jstr(it["repository"], "full_name") : "";
            std::string title = jstr(it, "name");
            if (title.empty()) title = jstr(it, "path", "Code match");
            out.push_back(make(name, full, title, jstr(it, "html_url"), "", "", jstr(it, "path")));
        }
    }
    return out;
}

// ---- website: ATS parsers + generic HTML ---------------------------------

inline std::vector<Listing> web_greenhouse(const std::string& name, const std::string& url) {
    std::string token = board_token(url);
    json data = json::parse(http::get("https://boards-api.greenhouse.io/v1/boards/" + token + "/jobs?content=false"));
    std::vector<Listing> out;
    for (auto& j : data.value("jobs", json::array())) {
        std::string loc = j.contains("location") && j["location"].is_object() ? jstr(j["location"], "name") : "";
        std::string date = jstr(j, "updated_at");
        out.push_back(make(name, token, jstr(j, "title"), jstr(j, "absolute_url"), loc, date.substr(0, 10)));
    }
    return out;
}

inline std::vector<Listing> web_lever(const std::string& name, const std::string& url) {
    std::string token = board_token(url);
    json data = json::parse(http::get("https://api.lever.co/v0/postings/" + token + "?mode=json"));
    std::vector<Listing> out;
    for (auto& j : data) {
        std::string loc = j.contains("categories") ? jstr(j["categories"], "location") : "";
        std::string apply = jstr(j, "hostedUrl");
        if (apply.empty()) apply = jstr(j, "applyUrl");
        std::string desc = jstr(j, "descriptionPlain");
        out.push_back(make(name, token, jstr(j, "text"), apply, loc, "",
                           desc.substr(0, std::min<size_t>(800, desc.size()))));
    }
    return out;
}

inline std::vector<Listing> web_ashby(const std::string& name, const std::string& url) {
    std::string token = board_token(url);
    json data = json::parse(
        http::get("https://api.ashbyhq.com/posting-api/job-board/" + token + "?includeCompensation=false"));
    std::vector<Listing> out;
    for (auto& j : data.value("jobs", json::array())) {
        std::string apply = jstr(j, "jobUrl");
        if (apply.empty()) apply = jstr(j, "applyUrl");
        std::string desc = jstr(j, "descriptionPlain");
        out.push_back(make(name, token, jstr(j, "title"), apply, jstr(j, "location"), "",
                           desc.substr(0, std::min<size_t>(800, desc.size()))));
    }
    return out;
}

// Workday boards render via JS but expose a JSON "CXS" API.
inline std::vector<Listing> web_workday(const std::string& name, const std::string& url) {
    std::string host = host_of(url);
    std::string tenant = host.substr(0, host.find('.'));

    // Parse path segments into locale (xx-XX) and site.
    std::string rest = url;
    size_t sep = rest.find("://");
    if (sep != std::string::npos) rest = rest.substr(sep + 3);
    std::string pathpart = rest.find('/') == std::string::npos ? "" : rest.substr(rest.find('/') + 1);
    std::string locale = "en-US", site;
    std::regex loc_re(R"([a-z]{2}-[A-Z]{2})");
    std::stringstream ss(pathpart);
    std::string seg;
    while (std::getline(ss, seg, '/')) {
        if (seg.empty()) continue;
        if (std::regex_match(seg, loc_re)) locale = seg;
        else if (site.empty()) site = seg;
    }
    if (site.empty()) throw std::runtime_error("could not determine Workday site from URL: " + url);

    std::string api = "https://" + host + "/wday/cxs/" + tenant + "/" + site + "/jobs";
    std::vector<Listing> out;
    int limit = 20, offset = 0;
    for (int page = 0; page < 50; ++page) {
        json body = {{"appliedFacets", json::object()}, {"limit", limit}, {"offset", offset}, {"searchText", ""}};
        json data = json::parse(http::post_json(api, body.dump()));
        auto postings = data.value("jobPostings", json::array());
        if (postings.empty()) break;
        for (auto& j : postings) {
            std::string ext = jstr(j, "externalPath");
            std::string apply = ext.empty() ? url : ("https://" + host + "/" + locale + "/" + site + ext);
            out.push_back(make(name, tenant, jstr(j, "title"), apply, jstr(j, "locationsText"),
                               jstr(j, "postedOn")));
        }
        offset += limit;
        if (offset >= jint(data, "total")) break;
    }
    return out;
}

inline bool looks_like_job(const std::string& text, const std::string& url, const std::string& base_host) {
    std::string low = util::to_lower(text + " " + url);
    for (const char* w : {"intern", "job", "career", "position", "role", "apply", "quant", "trad",
                          "research", "engineer", "analyst"})
        if (util::contains(low, w)) return true;
    return host_of(url) == base_host && util::contains(util::to_lower(url), "/job");
}

inline std::string url_join(const std::string& base, const std::string& href) {
    if (href.rfind("http://", 0) == 0 || href.rfind("https://", 0) == 0) return href;
    std::string scheme_host = base;
    size_t sep = base.find("://");
    if (sep != std::string::npos) {
        size_t slash = base.find('/', sep + 3);
        scheme_host = (slash == std::string::npos) ? base : base.substr(0, slash);
    }
    if (!href.empty() && href[0] == '/') return scheme_host + href;
    // Relative to the base path's directory.
    size_t last = base.find_last_of('/');
    return (last == std::string::npos ? base : base.substr(0, last + 1)) + href;
}

// Recursively collect every schema.org JobPosting object in a parsed JSON tree.
inline void find_jobpostings(const json& node, std::vector<json>& out) {
    if (node.is_array()) {
        for (auto& e : node) find_jobpostings(e, out);
    } else if (node.is_object()) {
        if (node.contains("@type")) {
            const json& t = node["@type"];
            bool jp = (t.is_string() && util::to_lower(t.get<std::string>()) == "jobposting");
            if (t.is_array())
                for (auto& x : t)
                    if (x.is_string() && util::to_lower(x.get<std::string>()) == "jobposting") jp = true;
            if (jp) out.push_back(node);
        }
        for (auto& [k, v] : node.items())
            if (v.is_object() || v.is_array()) find_jobpostings(v, out);
    }
}

inline std::string jsonld_location(const json& obj) {
    if (!obj.contains("jobLocation")) return "";
    json jl = obj["jobLocation"];
    if (jl.is_array()) jl = jl.empty() ? json::object() : jl[0];
    if (jl.is_object() && jl.contains("address") && jl["address"].is_object()) {
        const json& a = jl["address"];
        std::vector<std::string> parts;
        for (const char* k : {"addressLocality", "addressRegion", "addressCountry"})
            if (a.contains(k) && a[k].is_string()) parts.push_back(a[k].get<std::string>());
        std::string s;
        for (size_t i = 0; i < parts.size(); ++i) { if (i) s += ", "; s += parts[i]; }
        return s;
    }
    return "";
}

inline std::string jsonld_org(const json& obj) {
    if (obj.contains("hiringOrganization") && obj["hiringOrganization"].is_object()) {
        const json& org = obj["hiringOrganization"];
        if (org.contains("name") && org["name"].is_string()) return org["name"].get<std::string>();
    }
    return "";
}

inline std::string strip_tags(const std::string& s) {
    return util::trim(std::regex_replace(s, std::regex(R"(<[^>]+>)"), " "));
}

// Generic scrape: schema.org JobPosting JSON-LD first (reliable + carries a
// description we can scan for qualifications), then a job-ish anchor heuristic.
// Note: the Python version additionally supports a CSS `selector`; the C++
// generic path relies on JSON-LD + heuristic anchors instead.
inline std::vector<Listing> web_generic(const std::string& name, const std::string& url, const json& o) {
    std::string html = http::get(url);
    std::string base_host = host_of(url);
    std::string company = opt_str(o, "company", base_host);

    std::vector<Listing> out;
    std::set<std::string> seen;

    // (1) JSON-LD JobPosting blocks.
    std::regex ld_re(R"(<script[^>]*type=["']application/ld\+json["'][^>]*>([\s\S]*?)</script>)",
                     std::regex::icase);
    for (auto it = std::sregex_iterator(html.begin(), html.end(), ld_re); it != std::sregex_iterator(); ++it) {
        json data;
        try {
            data = json::parse((*it)[1].str());
        } catch (...) {
            continue;
        }
        std::vector<json> jobs;
        find_jobpostings(data, jobs);
        for (auto& obj : jobs) {
            std::string title = jstr(obj, "title");
            if (title.empty()) continue;
            std::string apply = jstr(obj, "url");
            if (apply.empty()) apply = url;
            if (seen.count(apply)) continue;
            seen.insert(apply);
            std::string org = jsonld_org(obj);
            std::string desc = strip_tags(jstr(obj, "description"));
            out.push_back(make(name, org.empty() ? company : org, title, apply, jsonld_location(obj),
                               "", desc.substr(0, std::min<size_t>(800, desc.size()))));
        }
    }

    // (2) Anchor heuristic.
    std::regex a_re(R"(<a[^>]+href=\"([^\"]+)\"[^>]*>(.*?)</a>)", std::regex::icase);
    for (auto it = std::sregex_iterator(html.begin(), html.end(), a_re); it != std::sregex_iterator(); ++it) {
        std::string href = (*it)[1].str();
        std::string text = std::regex_replace((*it)[2].str(), std::regex(R"(<[^>]+>)"), "");
        text = util::trim(text);
        if (href.empty() || text.size() < 3) continue;
        std::string full = url_join(url, href);
        if (seen.count(full)) continue;
        if (!looks_like_job(text, full, base_host)) continue;
        seen.insert(full);
        out.push_back(make(name, company, text, full, "", "", text));
    }
    return out;
}

inline std::vector<Listing> website(const std::string& name, const json& o) {
    std::string url = opt_str(o, "url");
    if (url.empty()) throw std::runtime_error("website source missing 'url'");
    std::string engine = util::to_lower(opt_str(o, "engine", "auto"));
    std::string host = host_of(url);

    auto has = [&](const char* s) { return util::contains(host, s); };
    if (engine == "greenhouse" || (engine == "auto" && has("greenhouse.io"))) return web_greenhouse(name, url);
    if (engine == "lever" || (engine == "auto" && has("lever.co"))) return web_lever(name, url);
    if (engine == "ashby" || (engine == "auto" && has("ashbyhq.com"))) return web_ashby(name, url);
    if (engine == "workday" || (engine == "auto" && has("myworkdayjobs.com"))) return web_workday(name, url);
    return web_generic(name, url, o);
}

// ---- dispatch -------------------------------------------------------------

inline std::vector<Listing> fetch(const SourceConfig& sc) {
    if (sc.type == "github_awesome") return github_awesome(sc.name, sc.options);
    if (sc.type == "github_repo") return github_repo(sc.name, sc.options);
    if (sc.type == "github_search") return github_search(sc.name, sc.options);
    if (sc.type == "website") return website(sc.name, sc.options);
    throw std::runtime_error("unknown source type: " + sc.type);
}

}  // namespace sources
