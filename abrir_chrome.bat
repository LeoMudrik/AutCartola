@echo off
REM Abre o Chrome normal com a porta de depuracao 9222 ligada, para o robo se conectar depois.
REM O Chrome exige um perfil separado para liberar a porta; o login fica salvo nele.
REM O perfil fica fora do OneDrive para nao ser sincronizado.
set PERFIL=%LOCALAPPDATA%\AutCartola\perfil_chrome
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%PERFIL%" --no-first-run --no-default-browser-check https://cartola.globo.com
