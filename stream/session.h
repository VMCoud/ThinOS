#pragma once
#include <Limelight.h>
#include <string>
#include <vector>

struct Options {
    STREAM_CONFIGURATION config{};
    std::string host, app, codec, decoder;
    bool absolute = false, multi = false, vsync = false, pacing = false;
    bool stats = false, hdr = false, yuv444 = false, audio = true;
};

Options parseOptions(const std::vector<std::string>& args);
int formats(const Options& options, int serverModes);
int terminationStatus(int error);
int stream(Options options);
