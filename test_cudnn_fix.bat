@echo off
set CT2_USE_EXPERIMENTAL_CUDNN=1
CALL C:\Users\netge\miniconda3\Scripts\activate.bat jarvis
python test_cudnn_fix.py
