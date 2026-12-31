#include "session.h"
#include "host.h"
#include "audio.h"
#include "input.h"
#include "renderer.h"
#include "stats.h"
#include <atomic>
#include <charconv>
#include <iostream>
#include <csignal>
#include <cerrno>

namespace {
std::atomic<int> ended{0};
volatile std::sig_atomic_t stopRequested = 0;

int number(const std::string& value, int low, int high) {
    int result = 0;
    const auto end = value.data() + value.size();
    auto parse = std::from_chars(value.data(), end, result);
    if (parse.ec != std::errc() || parse.ptr != end || result < low || result > high)
        throw Failure(64, "Invalid numeric option");
    return result;
}

struct SDLRuntime {
    ~SDLRuntime() { SDL_Quit(); }
};
}

Options parseOptions(const std::vector<std::string>& args) {
    if (args.size() < 2) throw Failure(64, "Missing app");
    Options options;
    options.host = args[0];
    options.app = args[1];
    auto& c = options.config;
    LiInitializeStreamConfiguration(&c);
    c.packetSize = 1392;
    c.streamingRemotely = STREAM_CFG_AUTO;
    c.audioConfiguration = AUDIO_CONFIGURATION_STEREO;
    c.colorSpace = COLORSPACE_REC_709;
    c.encryptionFlags = ENCFLG_ALL;
    std::map<std::string, bool*> flags = {
        {"vsync", &options.vsync}, {"frame-pacing", &options.pacing},
        {"absolute-mouse", &options.absolute}, {"multi-controller", &options.multi},
        {"performance-overlay", &options.stats}, {"yuv444", &options.yuv444},
        {"hdr", &options.hdr}, {"audio", &options.audio}
    };
    for (size_t i = 2; i < args.size(); ++i) {
        auto& key = args[i];
        auto next = [&]() -> const std::string& {
            if (++i >= args.size()) throw Failure(64, "Missing value");
            return args[i];
        };
        if (key == "--resolution") {
            auto& value = next();
            auto split = value.find('x');
            if (split == std::string::npos) throw Failure(64, "Invalid resolution");
            c.width = number(value.substr(0, split), 640, 7680);
            c.height = number(value.substr(split+1), 360, 4320);
        } else if (key == "--fps") c.fps = number(next(), 15, 240);
        else if (key == "--bitrate") c.bitrate = number(next(), 500, 150000);
        else if (key == "--video-codec") options.codec = next();
        else if (key == "--video-decoder") options.decoder = next();
        else {
            bool on = key.rfind("--no-", 0) != 0;
            if (key.rfind("--", 0) != 0 || !flags.count(key.substr(on ? 2 : 5)))
                throw Failure(64, "Invalid flag");
            *flags.at(key.substr(on ? 2 : 5)) = on;
        }
    }
    if (!c.width || !c.height || c.width%2 || c.height%2 || !c.fps || !c.bitrate ||
        (options.decoder != "auto" && options.decoder != "software" && options.decoder != "hardware") ||
        (options.codec != "auto" && options.codec != "H.264" && options.codec != "HEVC" && options.codec != "AV1"))
        throw Failure(64, "Invalid options");
    return options;
}

int formats(const Options& opt, int modes) {
    if (opt.hdr) return 0; // This X11 renderer has an SDR swap chain.
    int result = 0;
    auto add = [&](const char* name, int mode, int format) {
        if ((opt.codec == name || opt.codec == "auto") && (modes & mode)) result |= format;
    };
    if (opt.yuv444) {
        add("H.264", SCM_H264_HIGH8_444, VIDEO_FORMAT_H264_HIGH8_444);
        add("HEVC", SCM_HEVC_REXT8_444, VIDEO_FORMAT_H265_REXT8_444);
        add("AV1", SCM_AV1_HIGH8_444, VIDEO_FORMAT_AV1_HIGH8_444);
    } else {
        add("H.264", SCM_H264, VIDEO_FORMAT_H264);
        add("HEVC", SCM_HEVC, VIDEO_FORMAT_H265);
        add("AV1", SCM_AV1_MAIN8, VIDEO_FORMAT_AV1_MAIN8);
    }
    return result;
}

int terminationStatus(int error) {
    switch (error) {
    case ML_ERROR_GRACEFUL_TERMINATION: return 0;
    case -1: case ML_ERROR_NO_VIDEO_TRAFFIC: case ML_ERROR_NO_VIDEO_FRAME:
    case EPIPE: case ENETDOWN: case ENETUNREACH: case ECONNABORTED:
    case ECONNRESET: case ETIMEDOUT: case EHOSTUNREACH: return 75;
    default: return 70;
    }
}

int stream(Options options) {
    if (options.hdr) throw Failure(72, "HDR unavailable");
    SDLRuntime runtime;
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER | (options.audio ? SDL_INIT_AUDIO : 0)))
        throw Failure(71, "SDL unavailable");
    Input input(options.absolute, options.multi);
    Host host(options.host);
    auto launch = host.launch(options, input.mask());
    Renderer renderer(options);
    input.capture();
    SERVER_INFORMATION server{};
    server.address = options.host.c_str();
    server.serverInfoAppVersion = launch.version.c_str();
    server.serverInfoGfeVersion = launch.gfe.empty() ? nullptr : launch.gfe.c_str();
    server.rtspSessionUrl = launch.url.empty() ? nullptr : launch.url.c_str();
    server.serverCodecModeSupport = launch.modes;
    CONNECTION_LISTENER_CALLBACKS callbacks{};
    callbacks.connectionTerminated = [](int code) { ended = terminationStatus(code) + 1; };
    auto audio = audioCallbacks(options.audio);
    auto video = videoCallbacks(options);
    int rc = LiStartConnection(&server, &options.config, &callbacks, &video, &audio,
                               nullptr, 0, nullptr, 0);
    if (rc) return rc == -1 ? 70 : terminationStatus(rc);
    std::signal(SIGTERM, [](int) { stopRequested = 1; });
    std::cout << "CONNECTED" << std::endl;
    Stats stats;
    bool active = true;
    bool minimized = false;
    uint64_t next = 0;
    while (active && !stopRequested && !ended && !videoFailed()) {
        SDL_Event event;
        while (active && SDL_PollEvent(&event)) {
            if (event.type == SDL_WINDOWEVENT) {
                if (event.window.event == SDL_WINDOWEVENT_MINIMIZED) minimized = true;
                if (event.window.event == SDL_WINDOWEVENT_RESTORED ||
                    event.window.event == SDL_WINDOWEVENT_SHOWN) minimized = false;
            }
            active = input.handle(event, renderer.viewport(), options.stats);
        }
        auto now = LiGetMicroseconds();
        AVFrame* frame = !minimized && now >= next ? takeFrame() : nullptr;
        const bool presenting = frame != nullptr;
        if (frame) {
            bool ok = renderer.present(frame);
            av_frame_free(&frame);
            if (!ok) {
                rc = 71;
                break;
            }
            if (options.pacing) next = now + 1000000/options.config.fps;
        } else SDL_Delay(minimized ? 12 : 1);
        stats.tick(presenting, options.stats);
    }
    LiStopConnection();
    if (!active || stopRequested) return 0;
    if (videoFailed()) return 68;
    return ended ? ended.load()-1 : rc;
}
