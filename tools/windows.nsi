Unicode true
RequestExecutionLevel user
Name "Câmera local"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\CameraLocal"
SetCompressor zlib
!include "MUI2.nsh"
!include "x64.nsh"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CameraLocal"
!define MENU "$SMPROGRAMS\Câmera local"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "PortugueseBR"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK "Use o Windows de 64 bits."
    Abort
  ${EndIf}
FunctionEnd

!macro Stop
  IfFileExists "$INSTDIR\app\abrir-camera" 0 done
  ExecWait '"$INSTDIR\app\pythonw.exe" "$INSTDIR\app\abrir-camera" --stop' $0
  IfErrors failed
  StrCmp $0 "0" done
  failed:
    MessageBox MB_OK "Não foi possível encerrar o Câmera local. Reinicie o Windows e tente novamente." /SD IDOK
    Abort
  done:
!macroend

Section "Câmera local" Core
  SectionIn RO
  !insertmacro Stop
  SetOutPath "$INSTDIR\app"
  File /r "${STAGE}/*"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  CreateDirectory "${MENU}"
  CreateShortcut "${MENU}\Câmera local.lnk" "$INSTDIR\app\pythonw.exe" '"$INSTDIR\app\abrir-camera"'
  CreateShortcut "${MENU}\Encerrar Câmera local.lnk" "$INSTDIR\app\pythonw.exe" '"$INSTDIR\app\abrir-camera" --stop'
  WriteRegStr HKCU "${KEY}" "DisplayName" "Câmera local"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
SectionEnd

Section /o "Iniciar serviços ao entrar no Windows" Startup
  CreateShortcut "$SMSTARTUP\Câmera local.lnk" "$INSTDIR\app\pythonw.exe" '"$INSTDIR\app\abrir-camera" --serve-only'
SectionEnd

Section "Uninstall"
  !insertmacro Stop
  Delete "$SMSTARTUP\Câmera local.lnk"
  Delete "${MENU}\Câmera local.lnk"
  Delete "${MENU}\Encerrar Câmera local.lnk"
  RMDir "${MENU}"
  DeleteRegKey HKCU "${KEY}"
  Delete "$INSTDIR\app\.launch.lock"
  Delete "$INSTDIR\app\go2rtc.yaml"
  RMDir /r "$INSTDIR\app\logs"
  RMDir /r "$INSTDIR\app\recordings-cache"
  !include "${UNINSTALL}"
  RMDir "$INSTDIR\app"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
SectionEnd
