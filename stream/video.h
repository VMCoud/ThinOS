#pragma once
#include "session.h"
extern "C" {
#include <libavutil/frame.h>
}
int compatibleFormats(const Options& options, int modes);
int selectFormats(int available, int accelerated, const std::string& decoder);
DECODER_RENDERER_CALLBACKS videoCallbacks(const Options& options);
AVFrame* takeFrame();
bool videoFailed();
struct VideoSample;
VideoSample takeVideoSample();
const char* decoderName();
