#include "session.h"
#include "input.h"
#include "host.h"
#include <iostream>
#include <cerrno>

int main() {
    auto options = parseOptions({"pc", "Desktop", "--resolution", "1920x1080",
        "--fps", "60", "--bitrate", "20000", "--video-codec", "auto",
        "--video-decoder", "hardware", "--no-audio", "--absolute-mouse", "--vsync"});
    if (options.audio || !options.absolute || !options.vsync || options.config.width != 1920 ||
        options.config.bitrate != 20000 || options.config.height != 1080) return 1;
    if (formats(options, SCM_H264 | SCM_AV1_MAIN8) != (VIDEO_FORMAT_H264 | VIDEO_FORMAT_AV1_MAIN8)) return 2;
    options.codec = "HEVC";
    if (formats(options, SCM_H264) || formats(options, SCM_HEVC) != VIDEO_FORMAT_H265) return 3;
    options.yuv444 = true;
    if (formats(options, SCM_HEVC_REXT8_444) != VIDEO_FORMAT_H265_REXT8_444) return 4;
    if (terminationStatus(0) || terminationStatus(-100) != 75 ||
        terminationStatus(ECONNRESET) != 75 || terminationStatus(-103) == 75) return 5;
    if (virtualKey(SDL_SCANCODE_Z) != 'Z' || virtualKey(SDL_SCANCODE_RCTRL) != 163 ||
        virtualKey(SDL_SCANCODE_UNKNOWN) != 0) return 6;
    try {
        parseOptions({"pc", "app", "--fps", "60junk"});
        return 7;
    } catch (const Failure& e) {
        if (e.code != 64) return 8;
    }
    std::cout << "PASS native options, codecs, termination, keyboard\n";
}
