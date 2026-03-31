# setup_ffmpeg.ps1
# This script downloads a portable version of FFmpeg and places it in horizon/bin/ffmpeg

$ProgressPreference = 'SilentlyContinue'

$TargetFolder = Join-Path (Get-Location) "horizon\bin\ffmpeg"
$ZipFile = Join-Path (Get-Location) "ffmpeg.zip"

# FFmpeg download URL (Gyan.dev essentials build)
$Url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-git-essentials.7z"
# Since .7z requires extra tools, we use the .zip version
$Url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"

if (!(Test-Path $TargetFolder)) {
    New-Item -ItemType Directory -Force -Path $TargetFolder | Out-Null
}

Write-Host "--- HORIZON FFmpeg Installer ---"
Write-Host "Target: $TargetFolder"

try {
    Write-Host "Downloading FFmpeg (~100MB)... Please wait."
    Invoke-WebRequest -Uri $Url -OutFile $ZipFile
    
    Write-Host "Extracting..."
    # On Windows 10+, Expand-Archive is built-in
    Expand-Archive -Path $ZipFile -DestinationPath "$TargetFolder\temp" -Force
    
    # Move the bin folder contents up to where HORIZON expects them
    $BinFolder = Get-ChildItem -Path "$TargetFolder\temp\*\bin" -Recurse | Select-Object -First 1
    if ($BinFolder) {
        Copy-Item -Path "$($BinFolder.FullName)\*" -Destination $TargetFolder -Recurse -Force
        Write-Host "FFmpeg successfully installed to $TargetFolder"
    } else {
        Write-Error "Could not find bin folder in the extracted zip."
    }
}
catch {
    Write-Error "FFmpeg setup failed: $($_.Exception.Message)"
}
finally {
    # Cleanup
    if (Test-Path $ZipFile) { Remove-Item $ZipFile }
    if (Test-Path "$TargetFolder\temp") { Remove-Item "$TargetFolder\temp" -Recurse -Force }
}

Write-Host "`nVerifying installation..."
$FfmpegExe = Join-Path $TargetFolder "ffmpeg.exe"
if (Test-Path $FfmpegExe) {
    & $FfmpegExe -version | Select-Object -First 1
    Write-Host "`nSUCCESS: HORIZON can now use FFmpeg for high-performance audio!"
} else {
    Write-Host "`nERROR: FFmpeg binary not found in $TargetFolder"
}
