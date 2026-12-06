@echo off
pushd "%~dp0.."
retina_training\.venv\Scripts\python.exe -m retina_training.train classifier --encoder retina_training\checkpoints\mae.pt --output retina_training\checkpoints\classifier.pt --epochs 30 %*
set "training_exit=%errorlevel%"
popd
exit /b %training_exit%
