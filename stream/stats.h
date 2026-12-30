#pragma once
#include <cstdint>
struct VideoSample {
    uint64_t bytes = 0;
    uint64_t decoded = 0;
    uint64_t decodeUs = 0;
    uint64_t replaced = 0;

    int64_t meanUs() const {
        return decoded ? static_cast<int64_t>(decodeUs / decoded) : -1;
    }

    uint64_t kbps(uint64_t elapsedMs) const {
        return elapsedMs ? bytes * 8 / elapsedMs : 0;
    }
};

class Stats {
    uint64_t start = 0;
    int frames = 0;
public:
    void tick(bool presented, bool visible);
};
