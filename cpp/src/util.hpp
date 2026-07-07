// Shared utilities: HTTP (libcurl), string/URL/time helpers, hashing.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <ctime>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <curl/curl.h>

namespace util {

// ---- string helpers -------------------------------------------------------

inline std::string to_lower(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(),
                   [](unsigned char c) { return std::tolower(c); });
    return s;
}

inline std::string trim(const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

// Lowercase + collapse internal whitespace runs to a single space + trim.
inline std::string norm_text(const std::string& in) {
    std::string out;
    out.reserve(in.size());
    bool in_ws = false;
    for (unsigned char c : in) {
        if (std::isspace(c)) {
            in_ws = true;
        } else {
            if (in_ws && !out.empty()) out.push_back(' ');
            in_ws = false;
            out.push_back(std::tolower(c));
        }
    }
    return out;
}

inline bool contains(const std::string& hay, const std::string& needle) {
    return hay.find(needle) != std::string::npos;
}

inline std::string replace_all(std::string s, const std::string& from, const std::string& to) {
    if (from.empty()) return s;
    size_t pos = 0;
    while ((pos = s.find(from, pos)) != std::string::npos) {
        s.replace(pos, from.size(), to);
        pos += to.size();
    }
    return s;
}

// ---- hashing (stable fingerprint) ----------------------------------------

inline std::string fnv1a_hex(const std::string& s) {
    uint64_t h = 1469598103934665603ULL;
    for (unsigned char c : s) {
        h ^= c;
        h *= 1099511628211ULL;
    }
    char buf[17];
    std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)h);
    return buf;
}

// ---- time -----------------------------------------------------------------

inline std::string iso_utc(std::time_t t) {
    std::tm tm{};
    gmtime_r(&t, &tm);
    char b[32];
    std::strftime(b, sizeof(b), "%Y-%m-%dT%H:%M:%SZ", &tm);
    return b;
}

inline std::string now_iso() { return iso_utc(std::time(nullptr)); }

inline std::string human_utc(std::time_t t) {
    std::tm tm{};
    gmtime_r(&t, &tm);
    char b[32];
    std::strftime(b, sizeof(b), "%Y-%m-%d %H:%M UTC", &tm);
    return b;
}

// ---- URL normalization (for identity) ------------------------------------

inline const std::set<std::string>& tracking_params() {
    static const std::set<std::string> t = {
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        "gh_src", "gh_jid", "ref", "source", "src"};
    return t;
}

inline std::string normalize_url(const std::string& raw) {
    std::string url = trim(raw);
    if (url.empty()) return "";

    // Split off fragment.
    size_t hash = url.find('#');
    if (hash != std::string::npos) url = url.substr(0, hash);

    std::string scheme, rest = url;
    size_t sep = url.find("://");
    if (sep != std::string::npos) {
        scheme = to_lower(url.substr(0, sep));
        rest = url.substr(sep + 3);
    }

    std::string authority, pathq;
    size_t slash = rest.find('/');
    if (slash == std::string::npos) {
        authority = rest;
    } else {
        authority = rest.substr(0, slash);
        pathq = rest.substr(slash);
    }
    authority = to_lower(authority);

    std::string path = pathq, query;
    size_t q = pathq.find('?');
    if (q != std::string::npos) {
        path = pathq.substr(0, q);
        query = pathq.substr(q + 1);
    }
    if (path.size() > 1 && path.back() == '/') path.pop_back();
    if (path.empty()) path = "/";

    // Filter + sort query params.
    std::vector<std::string> kept;
    std::stringstream ss(query);
    std::string kv;
    while (std::getline(ss, kv, '&')) {
        if (kv.empty()) continue;
        std::string key = kv.substr(0, kv.find('='));
        if (tracking_params().count(to_lower(key))) continue;
        kept.push_back(kv);
    }
    std::sort(kept.begin(), kept.end());

    std::string out;
    if (!scheme.empty()) out += scheme + "://";
    out += authority + path;
    if (!kept.empty()) {
        out += "?";
        for (size_t i = 0; i < kept.size(); ++i) {
            if (i) out += "&";
            out += kept[i];
        }
    }
    return out;
}

}  // namespace util

// ---- HTTP (libcurl) -------------------------------------------------------

namespace http {

inline size_t write_cb(char* ptr, size_t size, size_t nmemb, void* userdata) {
    size_t n = size * nmemb;
    static_cast<std::string*>(userdata)->append(ptr, n);
    return n;
}

inline std::string request(const std::string& method, const std::string& url,
                           const std::vector<std::string>& headers = {},
                           const std::string& body = "") {
    CURL* c = curl_easy_init();
    if (!c) throw std::runtime_error("curl init failed");
    std::string out;
    struct curl_slist* hs = nullptr;
    for (const auto& h : headers) hs = curl_slist_append(hs, h.c_str());

    curl_easy_setopt(c, CURLOPT_URL, url.c_str());
    curl_easy_setopt(c, CURLOPT_WRITEFUNCTION, write_cb);
    curl_easy_setopt(c, CURLOPT_WRITEDATA, &out);
    curl_easy_setopt(c, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(c, CURLOPT_TIMEOUT, 25L);
    curl_easy_setopt(c, CURLOPT_USERAGENT, "quant-intern-scraper-cpp/1.0");
    if (hs) curl_easy_setopt(c, CURLOPT_HTTPHEADER, hs);
    if (method == "POST") {
        curl_easy_setopt(c, CURLOPT_POST, 1L);
        curl_easy_setopt(c, CURLOPT_POSTFIELDS, body.c_str());
        curl_easy_setopt(c, CURLOPT_POSTFIELDSIZE, (long)body.size());
    }

    CURLcode rc = curl_easy_perform(c);
    long status = 0;
    curl_easy_getinfo(c, CURLINFO_RESPONSE_CODE, &status);
    if (hs) curl_slist_free_all(hs);
    curl_easy_cleanup(c);

    if (rc != CURLE_OK)
        throw std::runtime_error(std::string("curl error: ") + curl_easy_strerror(rc) + " (" + url + ")");
    if (status < 200 || status >= 300)
        throw std::runtime_error("HTTP " + std::to_string(status) + " for " + url);
    return out;
}

inline std::string get(const std::string& url, const std::vector<std::string>& headers = {}) {
    return request("GET", url, headers);
}

inline std::string post_json(const std::string& url, const std::string& body,
                             std::vector<std::string> headers = {}) {
    headers.push_back("Content-Type: application/json");
    headers.push_back("Accept: application/json");
    return request("POST", url, headers, body);
}

inline std::string url_escape(const std::string& s) {
    CURL* c = curl_easy_init();
    char* e = curl_easy_escape(c, s.c_str(), (int)s.size());
    std::string r = e ? e : "";
    if (e) curl_free(e);
    curl_easy_cleanup(c);
    return r;
}

}  // namespace http
