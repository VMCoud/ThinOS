#include "stats.h"
#include "video.h"
#include <iostream>

void Stats::tick(bool presented, bool visible) {
    uint64_t now = LiGetMillis();
    if (!start) start = now;
    if (presented) ++frames;
    if (now - start < 1000) return;
    const auto video = takeVideoSample();
    uint32_t rtt = 0, variance = 0;
    bool known = LiGetEstimatedRttInfo(&rtt, &variance);
    std::cout << "STATS " << frames*1000/(now-start) << ' ' << (known ? int(rtt) : -1)
              << ' ' << decoderName() << ' ' << visible << ' ' << video.meanUs()
              << ' ' << video.replaced << ' ' << video.kbps(now - start) << std::endl;
    start = now;
    frames = 0;
}
