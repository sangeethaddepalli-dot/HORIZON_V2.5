$BaseDir = "d:/HORIZON-AI--v4--main/HORIZON-AI--v4--main/Project/horizon/bin/piper"
if (!(Test-Path $BaseDir)) { New-Item -ItemType Directory -Path $BaseDir -Force }

# URLs for Piper (Correct Windows release) and Models
$PiperUrl = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
$ModelEnUrl = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx"
$ModelEnConfig = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json"
$ModelHiUrl = "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/fenix/medium/hi_IN-fenix-medium.onnx"
$ModelHiConfig = "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/fenix/medium/hi_IN-fenix-medium.onnx.json"

Write-Host "--- Downloading Piper TTS Engine ---"
try {
    Write-Host "Downloading $($PiperUrl)..."
    Invoke-WebRequest -Uri $PiperUrl -OutFile "$BaseDir/piper.zip" -ErrorAction Stop
    Write-Host "Extracting..."
    $TempDir = "$BaseDir/temp_unzip"
    if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force }
    Expand-Archive -Path "$BaseDir/piper.zip" -DestinationPath $TempDir -Force
    
    # In 2023.11.14-2, the zip contains a folder named 'piper'
    $Exe = Get-ChildItem -Path $TempDir -Filter "piper.exe" -Recurse | Select-Object -First 1
    if ($Exe) {
        Copy-Item -Path $Exe.FullName -Destination "$BaseDir/piper.exe" -Force
        # Copy all contents of the folder where piper.exe is
        Get-ChildItem -Path $Exe.DirectoryName | Copy-Item -Destination $BaseDir -Recurse -Force
        Write-Host "Success: Piper engine installed."
    } else {
        Write-Error "Could not find piper.exe inside the ZIP."
    }
    Remove-Item $TempDir -Recurse -Force
    Remove-Item "$BaseDir/piper.zip" -Force
} catch {
    Write-Error "Failed to download/extract Piper: $_"
}

Write-Host "--- Downloading Models ---"
function Download-File($Url, $Dest) {
    Write-Host "Checking $($Dest)..."
    if (!(Test-Path $Dest) -or (Get-Item $Dest).Length -lt 1000) {
        Write-Host "Downloading $($Url)..."
        try {
            Invoke-WebRequest -Uri $Url -OutFile $Dest -ErrorAction Stop
        } catch {
            Write-Error "Failed to download $($Url): $_"
        }
    } else {
        Write-Host "Already exists: $Dest"
    }
}

Download-File $ModelEnUrl "$BaseDir/en_US-lessac-medium.onnx"
Download-File $ModelEnConfig "$BaseDir/en_US-lessac-medium.onnx.json"
Download-File $ModelHiUrl "$BaseDir/hi_IN-fenix-medium.onnx"
Download-File $ModelHiConfig "$BaseDir/hi_IN-fenix-medium.onnx.json"

Write-Host "--- Piper Setup Complete ---"
