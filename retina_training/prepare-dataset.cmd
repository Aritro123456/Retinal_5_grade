@echo off
pushd "%~dp0.."
retina_training\.venv\Scripts\python.exe -m retina_training.prepare_dataset %*
set "training_exit=%errorlevel%"
popd
exit /b %training_exit%
