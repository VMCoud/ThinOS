#include "renderer.h"
#include "host.h"
#include <algorithm>
extern "C" {
#include <libswscale/swscale.h>
}

Renderer::Renderer(const Options& options)
    : width(options.config.width), height(options.config.height) {
    SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "linear");
    // SDL can recreate the native window while choosing a renderer. Map only the final one.
    window.reset(SDL_CreateWindow("ThinOS", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                  width, height, SDL_WINDOW_FULLSCREEN_DESKTOP | SDL_WINDOW_HIDDEN));
    if (!window) throw Failure(71, "Window unavailable");
    int flags = options.vsync ? SDL_RENDERER_PRESENTVSYNC : 0;
    device.reset(SDL_CreateRenderer(window.get(), -1, SDL_RENDERER_ACCELERATED | flags));
    if (!device) device.reset(SDL_CreateRenderer(window.get(), -1, SDL_RENDERER_SOFTWARE));
    if (!device) throw Failure(71, "Renderer unavailable");
    SDL_SetYUVConversionMode(SDL_YUV_CONVERSION_BT709);
    SDL_ShowWindow(window.get());
    SDL_RenderClear(device.get());
    SDL_RenderPresent(device.get());
    SDL_ShowCursor(SDL_DISABLE);
}

Renderer::~Renderer() { sws_freeContext(scaler); }

SDL_Rect Renderer::viewport() const {
    int w, h;
    SDL_GetWindowSize(window.get(), &w, &h);
    int targetWidth = std::min(w, h * width / height);
    int targetHeight = std::min(h, w * height / width);
    return {(w-targetWidth)/2, (h-targetHeight)/2, targetWidth, targetHeight};
}

bool Renderer::present(AVFrame* frame) {
    Uint32 format = SDL_PIXELFORMAT_ARGB8888;
    if (frame->width == width && frame->height == height) {
        if (frame->format == AV_PIX_FMT_NV12) format = SDL_PIXELFORMAT_NV12;
        if (frame->format == AV_PIX_FMT_YUV420P) format = SDL_PIXELFORMAT_IYUV;
    }
    if (format != pixelFormat) {
        auto next = SDL_CreateTexture(device.get(), format, SDL_TEXTUREACCESS_STREAMING, width, height);
        if (!next && format != SDL_PIXELFORMAT_ARGB8888) {
            format = SDL_PIXELFORMAT_ARGB8888;
            if (pixelFormat != format)
                next = SDL_CreateTexture(device.get(), format, SDL_TEXTUREACCESS_STREAMING, width, height);
        }
        if (!next && pixelFormat != format) return false;
        if (next) texture.reset(next);
        pixelFormat = format;
    }
    auto data = frame->data;
    auto pitch = frame->linesize;
    if (format == SDL_PIXELFORMAT_NV12) {
        if (SDL_UpdateNVTexture(texture.get(), nullptr, data[0], pitch[0], data[1], pitch[1])) return false;
    } else if (format == SDL_PIXELFORMAT_IYUV) {
        if (SDL_UpdateYUVTexture(texture.get(), nullptr, data[0], pitch[0], data[1], pitch[1], data[2], pitch[2]))
            return false;
    } else {
        scaler = sws_getCachedContext(scaler, frame->width, frame->height, AVPixelFormat(frame->format),
                                      width, height, AV_PIX_FMT_BGRA, SWS_FAST_BILINEAR, nullptr, nullptr, nullptr);
        if (!scaler) return false;
        const int* matrix = sws_getCoefficients(SWS_CS_ITU709);
        sws_setColorspaceDetails(scaler, matrix, 0, matrix, 1, 0, 1<<16, 1<<16);
        void* pixels = nullptr;
        int stride[4]{};
        if (SDL_LockTexture(texture.get(), nullptr, &pixels, stride)) return false;
        uint8_t* output[4] = {static_cast<uint8_t*>(pixels)};
        int lines = sws_scale(scaler, frame->data, frame->linesize, 0, frame->height, output, stride);
        SDL_UnlockTexture(texture.get());
        if (lines != height) return false;
    }
    auto rect = viewport();
    if (SDL_RenderClear(device.get()) ||
        SDL_RenderCopy(device.get(), texture.get(), nullptr, &rect)) return false;
    SDL_RenderPresent(device.get());
    return true;
}
