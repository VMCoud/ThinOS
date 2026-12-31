#include "session.h"
#include "renderer.h"
#include "stats.h"
#include "input.h"
#include "host.h"
#include <iostream>
#include <fstream>
#include <cerrno>

struct WindowStartup {
    int shown = 0;
    bool ready = false;
};

static int SDLCALL observeWindow(void* data, SDL_Event* event) {
    if (event->type == SDL_WINDOWEVENT && event->window.event == SDL_WINDOWEVENT_SHOWN) {
        auto& startup = *static_cast<WindowStartup*>(data);
        auto window = SDL_GetWindowFromID(event->window.windowID);
        ++startup.shown;
        startup.ready = window && SDL_GetRenderer(window);
    }
    return 1;
}

static bool checkWindowStartup(const Options& options) {
    // Use the dummy driver in headless builds. Xvfb runs explicitly select x11.
    SDL_setenv("SDL_VIDEODRIVER", "dummy", 0);
    if (SDL_Init(SDL_INIT_VIDEO) != 0) {
        std::cerr << SDL_GetError() << '\n';
        return false;
    }
    WindowStartup startup;
    SDL_AddEventWatch(observeWindow, &startup);
    {
        Renderer renderer(options);
        SDL_PumpEvents();
        SDL_DelEventWatch(observeWindow, &startup);
    }
    SDL_Quit();
    std::cout << "Window shows: " << startup.shown << ", renderer ready: " << startup.ready << '\n';
    return startup.shown == 1 && startup.ready;
}

// Optional device check: a single 1080p Annex B IDR, repeated without presenting.
static bool checkDecode(Options options, const char* path, const char* mode) {
    std::ifstream input(path, std::ios::binary);
    std::vector<char> bytes((std::istreambuf_iterator<char>(input)), {});
    if (bytes.empty()) return false;
    options.decoder = mode;
    options.config.supportedVideoFormats = compatibleFormats(options, SCM_H264);
    auto callbacks = videoCallbacks(options);
    if (callbacks.setup(VIDEO_FORMAT_H264, 1920, 1080, 60, nullptr, 0)) return false;
    LENTRY entry{};
    entry.data = bytes.data();
    entry.length = static_cast<int>(bytes.size());
    DECODE_UNIT unit{};
    unit.fullLength = entry.length;
    unit.frameType = FRAME_TYPE_IDR;
    unit.bufferList = &entry;
    for (int i = 0; i < 8; ++i) {
        if (callbacks.submitDecodeUnit(&unit) != DR_OK) break;
    }
    auto stats = takeVideoSample();
    auto frame = takeFrame();
    std::cout << decoderName() << " decoded=" << stats.decoded << " replaced=" << stats.replaced << '\n';
    bool ok = frame && frame->width == 1920 && frame->height == 1080 &&
              stats.decoded == 8 && stats.replaced == 7 && !videoFailed();
    if (options.decoder == "hardware") ok = ok && frame->format == AV_PIX_FMT_NV12;
    if (ok && SDL_Init(SDL_INIT_VIDEO) == 0) {
        Renderer renderer(options);
        ok = renderer.present(frame);
    } else {
        ok = false;
    }
    SDL_Quit();
    av_frame_free(&frame);
    callbacks.cleanup();
    return ok;
}

int main(int argc, char** argv) {
    const int both = VIDEO_FORMAT_H264 | VIDEO_FORMAT_H265;
    if (selectFormats(both, VIDEO_FORMAT_H264, "auto") != VIDEO_FORMAT_H264 ||
        selectFormats(both, 0, "auto") != both ||
        selectFormats(both, 0, "hardware") ||
        selectFormats(both, VIDEO_FORMAT_H264, "software") != both) return 12;
    VideoSample sample;
    if (sample.meanUs() != -1 || sample.kbps(0)) return 9;
    sample = {3000000, 2, 4600, 4};
    if (sample.meanUs() != 2300 || sample.kbps(1200) != 20000) return 10;
    auto options = parseOptions({"pc", "Desktop", "--resolution", "1920x1080",
        "--fps", "60", "--bitrate", "20000", "--video-codec", "auto",
        "--video-decoder", "hardware", "--no-audio", "--absolute-mouse", "--vsync"});
    if (!checkWindowStartup(options)) return 11;
    if (argc == 3 && !checkDecode(options, argv[1], argv[2])) return 13;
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
