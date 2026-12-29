#pragma once
#include "session.h"
extern "C" {
#include <libavutil/frame.h>
}
int compatibleFormats(const Options& options, int modes);
DECODER_RENDERER_CALLBACKS videoCallbacks(const Options& options);
AVFrame* takeFrame();
bool videoFailed();
const char* decoderName();
