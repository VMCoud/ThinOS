#pragma once
#include "session.h"
#include <map>
#include <stdexcept>

struct Failure : std::runtime_error {
    int code;
    Failure(int status, const char* message) : runtime_error(message), code(status) {}
};

struct Launch {
    std::string version, gfe, url;
    int modes;
};

class Host {
    std::string address, cert, pinFile, pinnedKey;
    int port = 47984;
    std::string request(const std::string& path, bool tls = true, bool asset = false);
public:
    explicit Host(const std::string& host);
    void pair();
    bool paired();
    std::map<std::string, int> apps();
    std::string cover(const std::string& name);
    Launch launch(Options& options, int controllers);
};
