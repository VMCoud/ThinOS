#include "audio.h"
#include <SDL.h>
#include <opus/opus_multistream.h>

namespace {
SDL_AudioDeviceID device;
OpusMSDecoder* decoder;

void cleanup() {
    if (device) SDL_CloseAudioDevice(device);
    if (decoder) opus_multistream_decoder_destroy(decoder);
    device = 0;
    decoder = nullptr;
}

int init(int, POPUS_MULTISTREAM_CONFIGURATION config, void*, int) {
    if (config->channelCount != 2) return -1;
    int error;
    decoder = opus_multistream_decoder_create(config->sampleRate, 2, config->streams,
                                              config->coupledStreams, config->mapping, &error);
    if (!decoder) return -1;
    SDL_AudioSpec spec{};
    spec.freq = config->sampleRate;
    spec.format = AUDIO_S16SYS;
    spec.channels = 2;
    spec.samples = 512;
    device = SDL_OpenAudioDevice(nullptr, 0, &spec, nullptr, 0);
    if (!device) {
        cleanup();
        return -1;
    }
    SDL_PauseAudioDevice(device, 0);
    return 0;
}

void play(char* data, int size) {
    opus_int16 pcm[5760*2];
    int samples = opus_multistream_decode(decoder, reinterpret_cast<unsigned char*>(data),
                                           size, pcm, 5760, 0);
    if (samples <= 0) return;
    if (SDL_GetQueuedAudioSize(device) > 48000*4/10) SDL_ClearQueuedAudio(device);
    SDL_QueueAudio(device, pcm, samples*4);
}
}

AUDIO_RENDERER_CALLBACKS audioCallbacks(bool enabled) {
    AUDIO_RENDERER_CALLBACKS callbacks{};
    if (enabled) {
        callbacks.init = init;
        callbacks.cleanup = cleanup;
        callbacks.decodeAndPlaySample = play;
    }
    return callbacks;
}
