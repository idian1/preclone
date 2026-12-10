Unicode True
Name "Preclone"
OutFile "${SALIDA}"
InstallDir "$LOCALAPPDATA\Programs\Preclone"
RequestExecutionLevel user
ShowInstDetails show

!include "MUI2.nsh"

!define MUI_FINISHPAGE_TEXT "Preclone está configurado en Codex. Si Codex estaba abierto, reinícialo. Luego abre un chat local y pide usar Preclone para clonar un repositorio."
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section "Preclone"
    SetOutPath "$INSTDIR"
    File /r "${PAQUETE}\*"
    WriteUninstaller "$INSTDIR\Desinstalar-Preclone.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Preclone" "DisplayName" "Preclone"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Preclone" "UninstallString" '"$INSTDIR\Desinstalar-Preclone.exe"'
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Preclone" "InstallLocation" "$INSTDIR"

    nsExec::ExecToLog '"$INSTDIR\servidor\preclone.exe" --registrar-codex'
    Pop $0
    ${If} $0 != "0"
        MessageBox MB_OK|MB_ICONSTOP "No se pudo conectar Preclone a Codex. Revisa los detalles de la instalación." /SD IDOK
        SetErrorLevel 1
        Abort
    ${EndIf}
SectionEnd

Section "Uninstall"
    nsExec::ExecToLog '"$INSTDIR\servidor\preclone.exe" --desregistrar-codex'
    Pop $0
    ${If} $0 != "0"
        MessageBox MB_OK|MB_ICONSTOP "No se pudo quitar la entrada de Codex. Revisa su configuración e intenta de nuevo." /SD IDOK
        SetErrorLevel 1
        Abort
    ${EndIf}
    RMDir /r "$INSTDIR\servidor"
    RMDir /r "$INSTDIR\git"
    RMDir /r "$INSTDIR\modelo"
    Delete "$INSTDIR\Desinstalar-Preclone.exe"
    RMDir "$INSTDIR"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Preclone"
SectionEnd
