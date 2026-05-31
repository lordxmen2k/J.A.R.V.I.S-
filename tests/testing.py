import os
os.add_dll_directory(r"C:\Users\netge\miniconda3\envs\jarvis\Library\bin")

from bark import generate_audio
from bark.generation import preload_models
preload_models()