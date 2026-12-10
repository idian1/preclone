param(
    [string]$Salida = (Join-Path $PSScriptRoot '..\dist-windows')
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$proyecto = Split-Path -Parent $PSScriptRoot
$salidaFinal = [IO.Path]::GetFullPath($Salida)
$temporal = Join-Path ([IO.Path]::GetTempPath()) ('preclone-' + [Guid]::NewGuid())
$paquete = Join-Path $temporal 'paquete'
$gitVersion = '2.56.1'
$gitEtiqueta = "v$gitVersion.windows.1"
$gitSha256 = '4a92850b6e917da4fd010669b614b55dccf5b0ec333a534cc4be4700dfefdafd'
$nsis = (Get-Command makensis.exe -ErrorAction SilentlyContinue).Source
if (-not $nsis) {
    $nsis = Join-Path ${env:ProgramFiles(x86)} 'NSIS\makensis.exe'
}

New-Item -ItemType Directory -Force $salidaFinal, $paquete | Out-Null
try {
    python -c 'import struct, sys; assert sys.platform == "win32" and struct.calcsize("P") == 8'
    python -m pip install "$proyecto[mcp]" 'PyInstaller==6.22.3' 'tomlkit==0.15.3'
    python -m PyInstaller --noconfirm --onedir --console --hide-console hide-early `
        --name preclone --distpath (Join-Path $temporal 'dist') `
        --workpath (Join-Path $temporal 'build') --specpath $temporal `
        --hidden-import sklearn.pipeline --hidden-import sklearn.feature_extraction.text `
        --hidden-import sklearn.linear_model --hidden-import anyio._backends._asyncio --copy-metadata mcp `
        (Join-Path $PSScriptRoot 'preclone_escritorio.py')
    Move-Item (Join-Path $temporal 'dist\preclone') (Join-Path $paquete 'servidor')

    $artefactos = Join-Path $proyecto 'artefactos\oficial'
    $modelo = python -m preclone.modelo_oficial $artefactos
    $carpetaModelo = New-Item -ItemType Directory (Join-Path $paquete 'modelo')
    Copy-Item $modelo, (Join-Path $artefactos 'procedencia.json') $carpetaModelo.FullName

    $zipGit = Join-Path $temporal 'mingit.zip'
    Invoke-WebRequest "https://github.com/git-for-windows/git/releases/download/$gitEtiqueta/MinGit-$gitVersion-64-bit.zip" `
        -OutFile $zipGit
    if ((Get-FileHash $zipGit -Algorithm SHA256).Hash -ne $gitSha256) {
        throw 'La descarga de MinGit no coincide con el SHA-256 oficial.'
    }
    Expand-Archive -LiteralPath $zipGit -DestinationPath (Join-Path $paquete 'git')
    Set-Content -Encoding utf8 (Join-Path $paquete 'git\Procedencia-Preclone.txt') @"
Git for Windows, MinGit $gitVersion
Binarios y avisos originales de la distribución oficial.
Código fuente correspondiente: https://github.com/git-for-windows/git/tree/$gitEtiqueta
"@

    $ejecutable = Join-Path $paquete 'servidor\preclone.exe'
    & $ejecutable --verificar
    $instalador = Join-Path $salidaFinal 'Preclone-Setup.exe'
    & $nsis "/DPAQUETE=$paquete" "/DSALIDA=$instalador" (Join-Path $PSScriptRoot 'Preclone-Setup.nsi')
    Get-FileHash $instalador -Algorithm SHA256
}
finally {
    Remove-Item $temporal -Recurse -Force
}
