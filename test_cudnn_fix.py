import os
os.environ["CT2_USE_EXPERIMENTAL_CUDNN"] = "1"

from faster_whisper import WhisperModel
w = WhisperModel("tiny", device="cuda", compute_type="float16")
print("Whisper ok")

from kokoro import KPipeline
p = KPipeline(lang_code="a")
for gs, ps, audio in p("Hello", voice="af_heart"):
    pass
print("Kokoro ok")
