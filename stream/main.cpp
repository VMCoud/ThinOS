#include "host.h"
#include <curl/curl.h>
#include <sys/stat.h>
#include <iostream>
#include <regex>

int main(int argc, char** argv) {
    umask(0077);
    if (argc == 2 && std::string(argv[1]) == "--version") {
        std::cout << "ThinOS Stream 1\n";
        return 0;
    }
    if (argc < 3 || std::string(argv[2]).size() > 253 ||
        !std::regex_match(argv[2], std::regex("[A-Za-z0-9][A-Za-z0-9.-]*")))
        return 64;
    if (curl_global_init(CURL_GLOBAL_DEFAULT)) return 70;
    try {
        std::string action(argv[1]);
        if (action == "stream") return stream(parseOptions({argv + 2, argv + argc}));
        Host host(argv[2]);
        if (action == "pair") host.pair();
        else if (action == "probe") std::cout << (host.paired() ? "PAIRED" : "ONLINE") << '\n';
        else if (action == "list") {
            for (const auto& app : host.apps()) std::cout << app.first << '\n';
        } else if (action == "cover" && argc == 4) std::cout << host.cover(argv[3]);
        else return 64;
        return 0;
    } catch (const Failure& error) {
        return error.code;
    } catch (const std::exception&) {
        return 70;
    }
}
