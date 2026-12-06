@echo off
pushd "%~dp0.."
retina_training\.venv\Scripts\python.exe -m retina_training.train mae --output retina_training\checkpoints\mae.pt --epochs 100 %*
set "training_exit=%errorlevel%"
popd
exit /b %training_exit%
