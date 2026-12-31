#include "video.h"
#include "stats.h"
#include <atomic>
#include <cstring>
#include <mutex>
extern "C" {
#include <libavcodec/avcodec.h>
#include <libavutil/hwcontext.h>
#include <libavutil/hwcontext_vaapi.h>
}

namespace {
// moonlight-common-c permits a single active session per process.
AVCodecContext* decoder;
AVFrame* latest;
std::mutex frameLock;
VideoSample sample;
std::atomic<bool> failed{false}, hardware{false};
const Options* options;
int decodeErrors;
int hardwareFormats;
int streamFormat;
std::atomic<bool> fallbackRequested{false};

const AVCodec* hardwareCodec(AVCodecID id) {
    auto codec = id == AV_CODEC_ID_AV1 ? avcodec_find_decoder_by_name("av1") : avcodec_find_decoder(id);
    if (!codec) return nullptr;
    for (int index = 0; auto config = avcodec_get_hw_config(codec, index); ++index)
        if (config->device_type == AV_HWDEVICE_TYPE_VAAPI &&
            (config->methods & AV_CODEC_HW_CONFIG_METHOD_HW_DEVICE_CTX)) return codec;
    return nullptr;
}

int probeHardware(const Options& settings) {
    AVBufferRef* device = nullptr;
    if (av_hwdevice_ctx_create(&device, AV_HWDEVICE_TYPE_VAAPI, nullptr, nullptr, 0) < 0)
        return 0;
    auto context = reinterpret_cast<AVHWDeviceContext*>(device->data);
    auto display = static_cast<AVVAAPIDeviceContext*>(context->hwctx)->display;
    auto supports = [&](VAProfile profile, AVCodecID id, unsigned pixelFormat) {
        VAConfigAttrib attrs[] = {{VAConfigAttribRTFormat, 0}, {VAConfigAttribMaxPictureWidth, 0},
                                  {VAConfigAttribMaxPictureHeight, 0}};
        if (!hardwareCodec(id) || vaGetConfigAttributes(display, profile, VAEntrypointVLD, attrs, 3)
                                  != VA_STATUS_SUCCESS) return false;
        auto fits = [](unsigned limit, int size) {
            return !limit || limit == VA_ATTRIB_NOT_SUPPORTED || limit >= static_cast<unsigned>(size);
        };
        return attrs[0].value != VA_ATTRIB_NOT_SUPPORTED && (attrs[0].value & pixelFormat) &&
               fits(attrs[1].value, settings.config.width) && fits(attrs[2].value, settings.config.height);
    };
    int result = 0;
    if (supports(VAProfileH264High, AV_CODEC_ID_H264, VA_RT_FORMAT_YUV420)) result |= VIDEO_FORMAT_H264;
    if (supports(VAProfileHEVCMain, AV_CODEC_ID_HEVC, VA_RT_FORMAT_YUV420)) result |= VIDEO_FORMAT_H265;
    if (supports(VAProfileHEVCMain444, AV_CODEC_ID_HEVC, VA_RT_FORMAT_YUV444)) result |= VIDEO_FORMAT_H265_REXT8_444;
    if (supports(VAProfileAV1Profile0, AV_CODEC_ID_AV1, VA_RT_FORMAT_YUV420)) result |= VIDEO_FORMAT_AV1_MAIN8;
    av_buffer_unref(&device);
    return result;
}

AVPixelFormat chooseFormat(AVCodecContext*, const AVPixelFormat* choices) {
    AVPixelFormat fallback = AV_PIX_FMT_NONE;
    for (; *choices != AV_PIX_FMT_NONE; ++choices) {
        if (*choices == AV_PIX_FMT_VAAPI) return *choices;
        if (*choices == AV_PIX_FMT_YUV420P || *choices == AV_PIX_FMT_YUV444P)
            fallback = *choices;
    }
    return options->decoder == "hardware" ? AV_PIX_FMT_NONE : fallback;
}

void cleanup() {
    avcodec_free_context(&decoder);
    std::lock_guard<std::mutex> guard(frameLock);
    av_frame_free(&latest);
}

bool openDecoder(int format, int width, int height, bool tryHardware) {
    AVCodecID id = format & VIDEO_FORMAT_MASK_AV1 ? AV_CODEC_ID_AV1 :
                   format & VIDEO_FORMAT_MASK_H265 ? AV_CODEC_ID_HEVC : AV_CODEC_ID_H264;
    const AVCodec* codec = tryHardware ? hardwareCodec(id) : avcodec_find_decoder(id);
    if (!codec) return false;
    decoder = avcodec_alloc_context3(codec);
    if (!decoder) return false;
    decoder->width = width;
    decoder->height = height;
    decoder->flags |= AV_CODEC_FLAG_LOW_DELAY;
    decoder->thread_type = FF_THREAD_SLICE;
    decoder->thread_count = tryHardware ? 1 : 4;
    if (tryHardware) {
        if (av_hwdevice_ctx_create(&decoder->hw_device_ctx, AV_HWDEVICE_TYPE_VAAPI,
                                   nullptr, nullptr, 0) < 0) {
            cleanup();
            return false;
        }
        decoder->get_format = chooseFormat;
    }
    if (avcodec_open2(decoder, codec, nullptr) < 0) {
        cleanup();
        return false;
    }
    return true;
}

int setup(int format, int width, int height, int, void*, int) {
    if (!(format & options->config.supportedVideoFormats)) return -1;
    streamFormat = format;
    decodeErrors = 0;
    hardware = false;
    failed = false;
    fallbackRequested = false;
    if ((hardwareFormats & format) && openDecoder(format, width, height, true)) return 0;
    return options->decoder != "hardware" && openDecoder(format, width, height, false) ? 0 : -1;
}

int submit(PDECODE_UNIT unit) {
    // Reopen only on the decoder thread, never from the presentation thread.
    if (failed || !decoder) return DR_NEED_IDR;
    if (fallbackRequested.exchange(false) && decoder->hw_device_ctx) {
        int width = decoder->width, height = decoder->height;
        cleanup();
        hardware = false;
        decodeErrors = 0;
        if (!openDecoder(streamFormat, width, height, false)) {
            failed = true;
            return DR_NEED_IDR;
        }
        if (unit->frameType != FRAME_TYPE_IDR) return DR_NEED_IDR;
    }
    if (unit->fullLength <= 0 || unit->fullLength > 64*1024*1024) return DR_NEED_IDR;
    AVPacket* packet = av_packet_alloc();
    if (!packet || av_new_packet(packet, unit->fullLength) < 0) {
        av_packet_free(&packet);
        failed = true;
        return DR_NEED_IDR;
    }
    int length = 0;
    for (auto part = unit->bufferList; part; part = part->next) {
        if (part->length < 0 || part->length > packet->size - length) {
            av_packet_free(&packet);
            return DR_NEED_IDR;
        }
        memcpy(packet->data + length, part->data, part->length);
        length += part->length;
    }
    auto started = LiGetMicroseconds();
    {
        std::lock_guard<std::mutex> guard(frameLock);
        sample.bytes += length;
    }
    int status = length == packet->size ? avcodec_send_packet(decoder, packet) : -1;
    av_packet_free(&packet);
    while (status >= 0) {
        AVFrame* frame = av_frame_alloc();
        status = frame ? avcodec_receive_frame(decoder, frame) : AVERROR(ENOMEM);
        if (status < 0) {
            av_frame_free(&frame);
            if (status == AVERROR(EAGAIN)) return DR_OK;
            break;
        }
        hardware = frame->format == AV_PIX_FMT_VAAPI;
        if (!hardware && options->decoder == "hardware") {
            av_frame_free(&frame);
            failed = true;
            return DR_NEED_IDR;
        }
        decodeErrors = 0;
        const auto finished = LiGetMicroseconds();
        std::lock_guard<std::mutex> guard(frameLock);
        sample.decodeUs += finished - started;
        started = finished;
        ++sample.decoded;
        if (latest) ++sample.replaced;
        av_frame_free(&latest);
        latest = frame;
    }
    if (++decodeErrors >= 3) {
        if (decoder->hw_device_ctx && options->decoder == "auto") fallbackRequested = true;
        else failed = true;
    }
    return DR_NEED_IDR;
}
}

int selectFormats(int available, int accelerated, const std::string& mode) {
    accelerated &= available;
    if (mode == "software" || (mode == "auto" && !accelerated)) return available;
    return accelerated;
}

int compatibleFormats(const Options& settings, int modes) {
    hardwareFormats = settings.decoder == "software" ? 0 : probeHardware(settings);
    return selectFormats(formats(settings, modes), hardwareFormats, settings.decoder);
}

VideoSample takeVideoSample() {
    std::lock_guard<std::mutex> guard(frameLock);
    const auto result = sample;
    sample = {};
    return result;
}

AVFrame* takeFrame() {
    AVFrame* frame;
    {
        std::lock_guard<std::mutex> guard(frameLock);
        frame = latest;
        latest = nullptr;
    }
    if (!frame || frame->format != AV_PIX_FMT_VAAPI) return frame;
    // Only download the selected surface. Superseded frames stay on the GPU.
    AVFrame* cpu = av_frame_alloc();
    if (!cpu || av_hwframe_transfer_data(cpu, frame, 0) < 0) {
        av_frame_free(&cpu);
        if (options->decoder == "auto") fallbackRequested = true;
        else failed = true;
    }
    av_frame_free(&frame);
    return cpu;
}

bool videoFailed() { return failed; }
const char* decoderName() { return hardware ? "VA-API" : "CPU"; }

DECODER_RENDERER_CALLBACKS videoCallbacks(const Options& settings) {
    options = &settings;
    DECODER_RENDERER_CALLBACKS callbacks{};
    callbacks.setup = setup;
    callbacks.submitDecodeUnit = submit;
    callbacks.cleanup = cleanup;
    return callbacks;
}
