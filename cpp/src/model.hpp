// Listing model + fingerprint.
#pragma once

#include <string>

#include "util.hpp"

struct Listing {
    std::string company;
    std::string title;
    std::string apply_url;
    std::string location;
    std::string posted_date;
    std::string raw_snippet;
    std::string source_name;
    std::string first_seen;
    std::string last_seen;
    bool active = true;
    std::string fingerprint;

    // Compute the stable identity from company + title + normalized URL.
    void finalize() {
        company = util::trim(company);
        title = util::trim(title);
        apply_url = util::trim(apply_url);
        location = util::trim(location);
        fingerprint = util::fnv1a_hex(util::norm_text(company) + "|" +
                                      util::norm_text(title) + "|" +
                                      util::normalize_url(apply_url));
    }
};
