#include "stats.h"
#include "video.h"
#include <iostream>

void Stats::tick(bool presented, bool visible) {
    uint64_t now = LiGetMillis();
    if (!start) start = now;
    if (presented) ++frames;
    if (now - start < 1000) return;
    uint32_t rtt = 0, variance = 0;
    bool known = LiGetEstimatedRttInfo(&rtt, &variance);
    std::cout << "STATS " << frames*1000/(now-start) << ' ' << (known ? int(rtt) : -1)
              << ' ' << decoderName() << ' ' << visible << std::endl;
    start = now;
    frames = 0;
}
