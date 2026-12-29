#pragma once
#include <SDL.h>
#include <array>
#include <set>

int virtualKey(SDL_Scancode code);
class Input {
    std::array<SDL_GameController*, 4> pads{};
    std::set<int> keys, buttons;
    int limit;
    bool absolute, captured = true;
    void attach(int index);
    void update(int slot);
    void release();
public:
    Input(bool absolute, bool multi);
    ~Input();
    void capture();
    int mask() const;
    bool handle(const SDL_Event& event, SDL_Rect area, bool& stats);
};
