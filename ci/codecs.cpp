// Device-only link test. Never executed on a macOS host.
extern "C" const char *aom_codec_build_config(void);
struct x265_api;
extern "C" const x265_api *x265_api_get_209(int);
#ifdef PROBE_FFMPEG
extern "C" {
#  include <libavcodec/avcodec.h>
#  include <libavformat/avformat.h>
}
#endif

int main()
{
  if (!aom_codec_build_config() || !x265_api_get_209(0)) {
    return 1;
  }
#ifdef PROBE_FFMPEG
  if (!avcodec_find_encoder_by_name("libaom-av1") ||
      !avcodec_find_encoder_by_name("libx265") || !avcodec_find_encoder_by_name("libx264") ||
      !avcodec_find_decoder_by_name("libaom-av1") || !av_guess_format("mp4", nullptr, nullptr)) {
    return 2;
  }
#endif
  return 0;
}
