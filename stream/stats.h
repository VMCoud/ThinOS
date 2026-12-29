#pragma once
#include <cstdint>
class Stats {
    uint64_t start = 0;
    int frames = 0;
public:
    void tick(bool presented, bool visible);
};
