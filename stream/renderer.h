#pragma once
#include "video.h"
#include <SDL.h>
#include <memory>

class Renderer {
    std::unique_ptr<SDL_Window, decltype(&SDL_DestroyWindow)> window{nullptr, SDL_DestroyWindow};
    std::unique_ptr<SDL_Renderer, decltype(&SDL_DestroyRenderer)> device{nullptr, SDL_DestroyRenderer};
    std::unique_ptr<SDL_Texture, decltype(&SDL_DestroyTexture)> texture{nullptr, SDL_DestroyTexture};
    struct SwsContext* scaler = nullptr;
    int width, height;
    Uint32 pixelFormat = SDL_PIXELFORMAT_UNKNOWN;
public:
    explicit Renderer(const Options& options);
    ~Renderer();
    bool present(AVFrame* frame);
    SDL_Rect viewport() const;
};
