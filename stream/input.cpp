#include "input.h"
#include <Limelight.h>
#include <algorithm>

int virtualKey(SDL_Scancode code) {
    if (code >= SDL_SCANCODE_A && code <= SDL_SCANCODE_Z) return 'A' + code - SDL_SCANCODE_A;
    if (code >= SDL_SCANCODE_1 && code <= SDL_SCANCODE_9) return '1' + code - SDL_SCANCODE_1;
    if (code >= SDL_SCANCODE_F1 && code <= SDL_SCANCODE_F12) return 0x70 + code - SDL_SCANCODE_F1;
    if (code >= SDL_SCANCODE_KP_1 && code <= SDL_SCANCODE_KP_9) return 0x61 + code - SDL_SCANCODE_KP_1;
    switch (code) {
    case SDL_SCANCODE_0: return '0';
    case SDL_SCANCODE_BACKSPACE: return 8;
    case SDL_SCANCODE_TAB: return 9;
    case SDL_SCANCODE_KP_ENTER:
    case SDL_SCANCODE_RETURN: return 13;
    case SDL_SCANCODE_ESCAPE: return 27;
    case SDL_SCANCODE_SPACE: return 32;
    case SDL_SCANCODE_PAGEUP: return 33;
    case SDL_SCANCODE_PAGEDOWN: return 34;
    case SDL_SCANCODE_END: return 35;
    case SDL_SCANCODE_HOME: return 36;
    case SDL_SCANCODE_LEFT: return 37;
    case SDL_SCANCODE_UP: return 38;
    case SDL_SCANCODE_RIGHT: return 39;
    case SDL_SCANCODE_DOWN: return 40;
    case SDL_SCANCODE_PRINTSCREEN: return 44;
    case SDL_SCANCODE_INSERT: return 45;
    case SDL_SCANCODE_DELETE: return 46;
    case SDL_SCANCODE_LGUI: return 91;
    case SDL_SCANCODE_RGUI: return 92;
    case SDL_SCANCODE_CAPSLOCK: return 20;
    case SDL_SCANCODE_LSHIFT: return 160;
    case SDL_SCANCODE_RSHIFT: return 161;
    case SDL_SCANCODE_LCTRL: return 162;
    case SDL_SCANCODE_RCTRL: return 163;
    case SDL_SCANCODE_LALT: return 164;
    case SDL_SCANCODE_RALT: return 165;
    case SDL_SCANCODE_SEMICOLON: return 186;
    case SDL_SCANCODE_EQUALS: return 187;
    case SDL_SCANCODE_COMMA: return 188;
    case SDL_SCANCODE_MINUS: return 189;
    case SDL_SCANCODE_PERIOD: return 190;
    case SDL_SCANCODE_SLASH: return 191;
    case SDL_SCANCODE_GRAVE: return 192;
    case SDL_SCANCODE_LEFTBRACKET: return 219;
    case SDL_SCANCODE_BACKSLASH: return 220;
    case SDL_SCANCODE_RIGHTBRACKET: return 221;
    case SDL_SCANCODE_APOSTROPHE: return 222;
    case SDL_SCANCODE_NUMLOCKCLEAR: return 144;
    case SDL_SCANCODE_KP_0: return 96;
    case SDL_SCANCODE_KP_MULTIPLY: return 106;
    case SDL_SCANCODE_KP_PLUS: return 107;
    case SDL_SCANCODE_KP_MINUS: return 109;
    case SDL_SCANCODE_KP_PERIOD: return 110;
    case SDL_SCANCODE_KP_DIVIDE: return 111;
    default: return 0;
    }
}

Input::Input(bool absolute, bool multi) : limit(multi ? 4 : 1), absolute(absolute) {
    for (int i = 0; i < SDL_NumJoysticks(); ++i) attach(i);
}

void Input::capture() {
    SDL_SetRelativeMouseMode(absolute ? SDL_FALSE : SDL_TRUE);
}

Input::~Input() {
    for (auto pad : pads) if (pad) SDL_GameControllerClose(pad);
}

int Input::mask() const {
    int active = 0;
    for (int i = 0; i < limit; ++i) if (pads[i]) active |= 1 << i;
    return active;
}

void Input::attach(int index) {
    if (!SDL_IsGameController(index)) return;
    int id = SDL_JoystickGetDeviceInstanceID(index);
    if (SDL_GameControllerFromInstanceID(id)) return;
    for (int i = 0; i < limit; ++i) {
        if (pads[i]) continue;
        pads[i] = SDL_GameControllerOpen(index);
        return;
    }
}

void Input::update(int slot) {
    auto pad = pads[slot];
    if (!pad) {
        LiSendMultiControllerEvent(slot, mask(), 0, 0, 0, 0, 0, 0, 0);
        return;
    }
    const int flags[] = {A_FLAG, B_FLAG, X_FLAG, Y_FLAG, BACK_FLAG, SPECIAL_FLAG, PLAY_FLAG,
                         LS_CLK_FLAG, RS_CLK_FLAG, LB_FLAG, RB_FLAG, UP_FLAG, DOWN_FLAG, LEFT_FLAG, RIGHT_FLAG};
    int state = 0;
    for (int i = 0; i < 15; ++i)
        if (SDL_GameControllerGetButton(pad, SDL_GameControllerButton(i))) state |= flags[i];
    auto axis = [pad](SDL_GameControllerAxis id) { return SDL_GameControllerGetAxis(pad, id); };
    LiSendMultiControllerEvent(slot, mask(), state, axis(SDL_CONTROLLER_AXIS_TRIGGERLEFT) >> 7,
        axis(SDL_CONTROLLER_AXIS_TRIGGERRIGHT) >> 7, axis(SDL_CONTROLLER_AXIS_LEFTX),
        ~axis(SDL_CONTROLLER_AXIS_LEFTY), axis(SDL_CONTROLLER_AXIS_RIGHTX), ~axis(SDL_CONTROLLER_AXIS_RIGHTY));
}

void Input::release() {
    for (int key : keys) LiSendKeyboardEvent(0x8000 | key, KEY_ACTION_UP, 0);
    for (int button : buttons) LiSendMouseButtonEvent(BUTTON_ACTION_RELEASE, button);
    keys.clear();
    buttons.clear();
}

bool Input::handle(const SDL_Event& event, SDL_Rect area, bool& stats) {
    switch (event.type) {
    case SDL_QUIT: return false;
    case SDL_WINDOWEVENT:
        if (event.window.event == SDL_WINDOWEVENT_FOCUS_LOST) release();
        break;
    case SDL_KEYDOWN:
    case SDL_KEYUP: {
        if (event.key.repeat) break;
        int key = virtualKey(event.key.keysym.scancode);
        int mod = event.key.keysym.mod;
        bool down = event.type == SDL_KEYDOWN;
        if (down && (mod & KMOD_CTRL) && (mod & KMOD_SHIFT) && (mod & KMOD_ALT)) {
            if (key == 'Q') return false;
            if (key == 'S') {
                stats = !stats;
                break;
            }
            if (key == 'Z') {
                release();
                captured = !captured;
                SDL_SetRelativeMouseMode(captured && !absolute ? SDL_TRUE : SDL_FALSE);
                SDL_ShowCursor(captured ? SDL_DISABLE : SDL_ENABLE);
                break;
            }
        }
        if (!key || !captured || (!down && !keys.erase(key))) break;
        if (down) keys.insert(key);
        int modifiers = (mod & KMOD_CTRL ? MODIFIER_CTRL : 0) | (mod & KMOD_SHIFT ? MODIFIER_SHIFT : 0) |
                        (mod & KMOD_ALT ? MODIFIER_ALT : 0) | (mod & KMOD_GUI ? MODIFIER_META : 0);
        LiSendKeyboardEvent(0x8000 | key, down ? KEY_ACTION_DOWN : KEY_ACTION_UP, modifiers);
        break;
    }
    case SDL_MOUSEMOTION:
        if (!captured || area.w < 2 || area.h < 2) break;
        if (absolute)
            LiSendMousePositionEvent(std::clamp(event.motion.x-area.x, 0, area.w-1),
                                     std::clamp(event.motion.y-area.y, 0, area.h-1), area.w, area.h);
        else LiSendMouseMoveEvent(event.motion.xrel, event.motion.yrel);
        break;
    case SDL_MOUSEBUTTONDOWN:
    case SDL_MOUSEBUTTONUP: {
        int button = event.button.button;
        if (!captured || button > 5) break;
        bool down = event.type == SDL_MOUSEBUTTONDOWN;
        if (down) buttons.insert(button);
        else buttons.erase(button);
        LiSendMouseButtonEvent(down ? BUTTON_ACTION_PRESS : BUTTON_ACTION_RELEASE, button);
        break;
    }
    case SDL_MOUSEWHEEL:
        if (captured && event.wheel.y) LiSendScrollEvent(event.wheel.y);
        if (captured && event.wheel.x) LiSendHScrollEvent(event.wheel.x);
        break;
    case SDL_CONTROLLERDEVICEADDED:
        attach(event.cdevice.which);
        for (int i = 0; i < limit; ++i) if (pads[i]) update(i);
        break;
    case SDL_CONTROLLERDEVICEREMOVED:
    case SDL_CONTROLLERBUTTONDOWN:
    case SDL_CONTROLLERBUTTONUP:
    case SDL_CONTROLLERAXISMOTION:
        for (int i = 0; i < limit; ++i) {
            if (!pads[i]) continue;
            if (event.type == SDL_CONTROLLERDEVICEREMOVED && !SDL_GameControllerGetAttached(pads[i])) {
                SDL_GameControllerClose(pads[i]);
                pads[i] = nullptr;
            }
            update(i);
        }
        break;
    }
    return true;
}
