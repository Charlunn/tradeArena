@echo off
chcp 65001 >nul
setlocal
if not exist "%~dp0runtime\python\python.exe" (
  echo 运行时不完整。请下载 Windows 免安装包并完整解压，不要下载 GitHub 自动生成的 Source code。
  pause
  exit /b 1
)
"%~dp0runtime\python\python.exe" "%~dp0release\windows_start.py" %*
pause
